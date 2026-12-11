"""Explicit, single-use manual entry requests for AmirCommandEA."""
import math
import os
import re
import secrets
import time

from django.http import HttpResponse
from psycopg.types.json import Jsonb
from rest_framework.decorators import api_view
from rest_framework.response import Response

from datetime import datetime, timezone
from assistant.manual_setup import SYMBOL, Policy, easy_trade_stops
from assistant.gemini.evidence import litefinance_session_gap
from assistant.timescale_store import connection, fetch_bars
from .fed_release import guard_setup
from .manual_setup import PROVIDERS, quote_and_specification
from .market_calendar import POST_RELEASE_WINDOW, calendar_snapshot, reaction_candle

TTL = 25
AI_MAX_RISK = .5
MANUAL_MAX_RISK = 1.0
EA_POLL_MAX_AGE = 40


def configuration():
    mode = os.getenv("AMIR_MANUAL_ENTRY_MODE")
    account = os.getenv("AMIR_MANUAL_ENTRY_ACCOUNT", "")
    server = os.getenv("AMIR_MANUAL_ENTRY_SERVER", "")
    token = os.getenv("AMIR_MANUAL_ENTRY_TOKEN", "")
    if mode in ("DEMO", "REAL") and account.isdecimal() and server and len(token) >= 32:
        return (account, server, mode)
    return None


def authorized(request, name, header):
    expected = os.getenv(name, "")
    supplied = request.headers.get(header, "")
    return bool(expected) and secrets.compare_digest(expected.encode(), supplied.encode())


def live_broker(conn, scope, now):
    quote, spec, issue = quote_and_specification(conn, now)
    if issue:
        raise ValueError(issue)
    if (quote["account"], quote["server"], quote["mode"]) != scope:
        raise ValueError("MT5 account or mode does not match the configured account.")
    if any(position["symbol"] == SYMBOL for position in quote["positions"]):
        raise ValueError("An XAUUSD position is already open.")
    return quote, spec


def validate(conn, provider, setup_id, scope, snapshot, now):
    row = conn.execute("SELECT payload FROM manual_trade_monitor WHERE provider=%s", (provider,)).fetchone()
    data = row[0] if row else {}
    if not 0 <= now - data.get("checked_at", 0) <= 15:
        raise ValueError("The setup monitor is stale.")
    payload = guard_setup(data, data.get("fed_source", {}), now)
    setup = payload.get("setup") or {}
    if payload.get("status") != "ENTRY_CONFIRMED" or setup.get("id") != setup_id or setup["expires_at"] <= now:
        raise ValueError("The selected entry is no longer confirmed.")
    if snapshot is None or now - snapshot["checked_at"] >= 1800:
        raise ValueError("The news calendar is unavailable.")
    recent = [event["at"] for event in snapshot["events"] if 0 <= now - event["at"] < POST_RELEASE_WINDOW]
    if recent:
        opened = math.ceil(max(recent) / 900) * 900
        breakout = next((e.get("candle") for e in setup["events"] if e["status"] == "WAIT_FOR_RETEST"), None)
        if not breakout or breakout < opened + 900 or not reaction_candle(opened, now):
            raise ValueError("A fresh post-release breakout and confirmation are required.")
    quote, spec = live_broker(conn, scope, now)
    levels = setup["levels"]
    side = setup["direction"]
    buy = side == "BUY"
    price = quote["ask"] if buy else quote["bid"]
    low, high = levels["zone"]
    spread_cap = setup["atr"] * Policy(**setup["policy"]).max_spread_atr
    if not low <= price <= high or quote["ask"] - quote["bid"] > spread_cap:
        raise ValueError("The current quote is outside the entry zone or the spread exceeds the limit.")
    if not (levels["stop"] < quote["bid"] < levels["tp1"] if buy else levels["tp1"] < quote["ask"] < levels["stop"]):
        raise ValueError("The stop or target is invalid at the current quote.")
    return setup, quote, spec, spread_cap


def manual_cost():
    try:
        return Policy(extra_cost=float(os.environ["MANUAL_SETUP_EXTRA_COST"])).extra_cost
    except (KeyError, ValueError):
        return None


def manual_tolerances(spec, cost):
    adverse = max(spec["tick_size"], cost / 2)
    try:
        favorable = float(os.getenv("AMIR_MANUAL_FAVORABLE_DEVIATION", "1.0"))
        if not math.isfinite(favorable) or not 0 <= favorable <= 5:
            raise ValueError()
    except ValueError:
        favorable = adverse
    return adverse, max(adverse, favorable)


def manual_context(conn, scope, side, bid, ask, now):
    quote, spec = live_broker(conn, scope, now)
    cost = manual_cost()
    if cost is None:
        raise ValueError("Configure the broker’s round-trip costs before using manual entry.")
    adverse, favorable = manual_tolerances(spec, cost)
    price = ask if side == "BUY" else bid
    zone = [price - favorable, price + adverse] if side == "BUY" else [price - adverse, price + favorable]
    cap = min(ask - bid, quote["ask"] - quote["bid"]) + spec["tick_size"]
    return {"direction": side, "expires_at": now + TTL,
            "levels": {"zone": zone, "cost": cost}}, quote, spec, cap


def check_manual_quote(quote, side, zone, cap):
    price = quote["ask"] if side == "BUY" else quote["bid"]
    if quote["ask"] - quote["bid"] > cap + 1e-9:
        raise ValueError("Spread widened beyond the reviewed limit. Review the latest quote.")
    if not zone[0] <= price <= zone[1]:
        adverse = price > zone[1] if side == "BUY" else price < zone[0]
        reason = "Unfavorable price movement" if adverse else "Favorable price movement"
        raise ValueError(f"{reason} exceeded the reviewed entry range. Review the latest quote.")


def easy_structure(conn, quote, spec, now):
    bars = fetch_bars(conn, SYMBOL, "M15", 50)
    result = easy_trade_stops(bars, quote, spec, now, litefinance_session_gap)
    if result["issue"]:
        return result
    opened = datetime.fromtimestamp(bars[-1]["time"], timezone.utc)
    closed = datetime.fromtimestamp(bars[-1]["time"] + 900, timezone.utc)
    receipt = conn.execute("""SELECT received_at FROM market_ingestion_events
        WHERE symbol=%s AND timeframe='M15' AND candle_open=%s AND received_at >= %s
        ORDER BY received_at DESC LIMIT 1""", (SYMBOL, opened, closed)).fetchone()
    if not receipt or receipt[0].timestamp() > now:
        return {"issue": "Latest M15 candle lacks a verified post-close receipt", "stops": {}}
    if quote["quote_time"] < result["candle_close"]:
        return {"issue": "Waiting for a quote after the latest M15 close", "stops": {}}
    return result


@api_view(["GET"])
def manual_quote(request):
    scope = configuration()
    if not scope:
        return Response({"detail": "EA order entry is disabled."}, status=403)
    try:
        with connection() as conn:
            now = time.time()
            quote, spec = live_broker(conn, scope, now)
            structure = easy_structure(conn, quote, spec, now) if request.query_params.get("easy") == "1" else None
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=409)
    cost = manual_cost()
    adverse, favorable = manual_tolerances(spec, cost) if cost is not None else (None, None)
    return Response({
        "symbol": SYMBOL, "bid": quote["bid"], "ask": quote["ask"],
        "easy_structure": structure,
        "quote_at": quote["quote_time"], "tick_size": spec["tick_size"],
        "balance": quote["balance"], "equity": quote["equity"], "currency": quote["currency"],
        "max_risk_percent": MANUAL_MAX_RISK,
        "cost": cost, "entry_tolerance": adverse, "favorable_tolerance": favorable,
        "min_stop_distance": spec["point"] * spec["stops_level"],
        "contract_size": spec["contract_size"], "tick_value_loss": spec["tick_value_loss"],
        "volume_min": spec["volume_min"], "volume_max": spec["volume_max"], "volume_step": spec["volume_step"],
    })


def order_payload(setup, quote, spec, spread_cap, volume, risk, stop, target):
    levels = setup["levels"]
    low, high = levels["zone"]
    tick = spec["tick_size"]
    if any(abs(value / tick - round(value / tick)) > 1e-7 for value in (stop, target)):
        raise ValueError("Stop Loss and Take Profit must match the broker’s price increment.")
    sign = 1 if setup["direction"] == "BUY" else -1
    exit_quote = quote["bid"] if sign == 1 else quote["ask"]
    near = low if sign == 1 else high
    worst = high if sign == 1 else low
    min_distance = spec["point"] * spec["stops_level"]
    if (sign * (near - stop) <= 0 or sign * (target - worst) <= 0
            or sign * (exit_quote - stop) <= min_distance
            or sign * (target - exit_quote) <= min_distance):
        raise ValueError("Stop Loss and Take Profit must bracket the entry zone and meet broker stop distances.")
    cost = levels["cost"]
    if "policy" in setup and (sign * (target - worst) - cost) / (sign * (worst - stop) + cost) < setup["policy"]["min_reward_risk"]:
        raise ValueError("The edited target falls below the setup’s cost-adjusted minimum reward/risk.")
    steps = (volume - spec["volume_min"]) / spec["volume_step"]
    loss = math.ceil((max(abs(low - stop), abs(high - stop)) + levels["cost"]) / spec["tick_size"])
    loss *= spec["tick_value_loss"] * volume
    budget = min(quote["balance"], quote["equity"]) * risk / 100
    if not spec["volume_min"] <= volume <= spec["volume_max"] or abs(steps - round(steps)) > 1e-7 or loss > budget:
        raise ValueError("The selected volume exceeds the live risk budget or broker lot limits.")
    return {"side": setup["direction"], "volume": volume, "stop": stop, "tp": target,
            "low": low, "high": high, "spread_cap": spread_cap, "risk": risk, "cost": levels["cost"]}


def ea_readiness(conn, scope, now):
    row = conn.execute("""
        SELECT polled_at,manual_risk_v2 FROM manual_entry_ea_poll
        WHERE account=%s AND server=%s AND mode=%s
    """, scope).fetchone()
    listening = bool(row and 0 <= now - row[0] <= EA_POLL_MAX_AGE)
    return listening, bool(listening and row[1])


@api_view(["GET", "POST"])
def entry_order(request):
    scope = configuration()
    if request.method == "GET":
        listening = manual_risk_v2 = False
        if scope:
            with connection() as conn:
                listening, manual_risk_v2 = ea_readiness(conn, scope, time.time())
        return Response({"enabled": scope is not None, "mode": scope[2] if scope else None,
                         "ea_listening": listening, "manual_risk_v2": manual_risk_v2})
    if not scope or not authorized(request, "AMIR_MANUAL_ENTRY_TOKEN", "X-Entry-Token"):
        return Response({"detail": "Order entry is disabled or the entry token is invalid."}, status=403)
    if not isinstance(request.data, dict):
        return Response({"detail": "Invalid order request."}, status=422)
    provider, setup_id = request.data.get("provider"), request.data.get("setup_id")
    volume, risk, stop, target = (request.data.get(key) for key in ("volume", "risk", "stop", "tp"))
    max_risk = MANUAL_MAX_RISK if provider == "manual" else AI_MAX_RISK
    if (not isinstance(provider, str) or (provider not in PROVIDERS and provider != "manual") or type(setup_id) is not int or not 0 < setup_id < 2**63
            or type(volume) not in (int, float) or not 0 < volume <= 1e6
            or type(risk) not in (int, float) or not 0 < risk <= max_risk):
        return Response({"detail": f"Review the order and enter a risk percentage up to {max_risk:g}%."}, status=422)
    if any(type(value) not in (int, float) or not 0 < value < 1e9 for value in (stop, target)):
        return Response({"detail": "Enter positive Stop Loss and Take Profit prices."}, status=422)
    manual = provider == "manual"
    side = request.data.get("side")
    if side not in ("BUY", "SELL"):
        return Response({"detail": "Select Buy or Sell."}, status=422)
    if manual:
        bid, ask, quoted_at = (request.data.get(key) for key in ("bid", "ask", "quote_at"))
        if (any(type(value) not in (int, float) for value in (bid, ask, quoted_at))
                or not 0 < bid < ask < 1e9 or not 0 <= time.time() - quoted_at <= 30):
            return Response({"detail": "Review a fresh MT5 quote."}, status=422)
    snapshot = None if manual else calendar_snapshot()
    try:
        with connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(847139)")
            now = time.time()
            account, server, _ = scope
            existing = conn.execute("""
                SELECT id,state,result FROM manual_entry_command
                WHERE account=%s AND server=%s AND provider=%s AND setup_id=%s
            """, (account, server, provider, setup_id)).fetchone()
            if existing:
                return Response({"id": existing[0], "state": existing[1], "result": existing[2]})
            listening, manual_risk_v2 = ea_readiness(conn, scope, now)
            if not listening:
                raise ValueError("AmirCommandEA is not polling. Check the EA and Algo Trading in MT5.")
            if manual and risk > AI_MAX_RISK and not manual_risk_v2:
                raise ValueError("Reload AmirCommandEA 4.21 for manual risk above 0.5%.")
            if conn.execute("""
                SELECT 1 FROM manual_entry_command WHERE account=%s AND server=%s
                  AND (state IN ('CLAIMED','UNKNOWN') OR (state='QUEUED' AND expires_at>%s))
            """, (account, server, now)).fetchone():
                raise ValueError("An order is pending or needs reconciliation in MT5.")
            if manual:
                setup, quote, spec, spread_cap = manual_context(conn, scope, side, bid, ask, now)
                check_manual_quote(quote, side, setup["levels"]["zone"], spread_cap)
            else:
                setup, quote, spec, spread_cap = validate(conn, provider, setup_id, scope, snapshot, now)
            payload = order_payload(setup, quote, spec, spread_cap, volume, risk, stop, target)
            if request.data.get("side") != payload["side"]:
                raise ValueError("The order values changed. Review the current levels.")
            row = conn.execute("""
                INSERT INTO manual_entry_command(provider,setup_id,account,server,expires_at,payload)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING id
            """, (provider, setup_id, account, server, min(now + TTL, setup["expires_at"]), Jsonb(payload))).fetchone()
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response({"id": row[0], "state": "QUEUED"}, status=201)


@api_view(["GET"])
def entry_status(request, command_id):
    if not authorized(request, "AMIR_MANUAL_ENTRY_TOKEN", "X-Entry-Token"):
        return Response({"detail": "Invalid entry token."}, status=403)
    with connection() as conn:
        row = conn.execute("SELECT state,expires_at,result FROM manual_entry_command WHERE id=%s", (command_id,)).fetchone()
    if not row:
        return Response({"detail": "Unknown order."}, status=404)
    state, expires, result = row
    if expires <= time.time():
        state = {"CLAIMED": "UNKNOWN", "QUEUED": "EXPIRED"}.get(state, state)
    return Response({"state": state, "result": result})


def ea_scope(request):
    scope = configuration()
    if not scope or not isinstance(request.data, dict) or not authorized(request, "AMIR_COLLECTOR_TOKEN", "X-Collector-Token"):
        return None
    received = tuple(request.data.get(k) for k in ("account", "server", "mode"))
    return scope if received == scope and request.data.get("symbol") == SYMBOL else None


@api_view(["POST"])
def claim(request):
    scope = ea_scope(request)
    if not scope:
        return Response({"detail": "Unauthorized."}, status=403)
    account, server, _ = scope
    with connection() as conn:
        now = time.time()
        conn.execute("""
            INSERT INTO manual_entry_ea_poll(account,server,mode,polled_at,manual_risk_v2)
            VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT (account,server,mode) DO UPDATE
            SET polled_at=excluded.polled_at,manual_risk_v2=excluded.manual_risk_v2
            WHERE manual_entry_ea_poll.manual_risk_v2 <= excluded.manual_risk_v2
               OR manual_entry_ea_poll.polled_at < excluded.polled_at - 40
        """, (*scope, now, request.data.get("manual_risk_v2") is True))
        pending = conn.execute("""
            SELECT provider FROM manual_entry_command WHERE account=%s AND server=%s
              AND state='QUEUED' AND expires_at>%s ORDER BY id LIMIT 1
        """, (account, server, time.time())).fetchone()
    if not pending:
        return HttpResponse(status=204)
    snapshot = None if pending[0] == "manual" else calendar_snapshot()
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847139)")
        now = time.time()
        row = conn.execute("""
            SELECT id,provider,setup_id,expires_at,payload FROM manual_entry_command
            WHERE account=%s AND server=%s AND state='QUEUED' AND expires_at>%s ORDER BY id LIMIT 1
        """, (account, server, now)).fetchone()
        if not row:
            return HttpResponse(status=204)
        command_id, provider, setup_id, expires, payload = row
        if provider == "manual" and payload["risk"] > AI_MAX_RISK and request.data.get("manual_risk_v2") is not True:
            return HttpResponse(status=204)
        try:
            if provider == "manual":
                quote, spec = live_broker(conn, scope, now)
                cap = payload["spread_cap"]
                zone = [payload["low"], payload["high"]]
                check_manual_quote(quote, payload["side"], zone, cap)
                setup = {"direction": payload["side"], "levels": {"zone": zone, "cost": payload["cost"]}}
            else:
                setup, quote, spec, cap = validate(conn, provider, setup_id, scope, snapshot, now)
            if order_payload(setup, quote, spec, cap, payload["volume"], payload["risk"], payload["stop"], payload["tp"]) != payload:
                raise ValueError("The reviewed order values changed.")
        except ValueError as exc:
            conn.execute("UPDATE manual_entry_command SET state='REJECTED',result=%s WHERE id=%s",
                         (Jsonb({"detail": str(exc)}), command_id))
            return HttpResponse(status=204)
        conn.execute("UPDATE manual_entry_command SET state='CLAIMED' WHERE id=%s", (command_id,))
    values = [command_id, int(expires), *(payload[k] for k in (
        "side", "volume", "stop", "tp", "low", "high", "spread_cap", "risk", "cost"))]
    if provider == "manual" and payload["risk"] > AI_MAX_RISK:
        values.append("MANUAL")
    return HttpResponse("|".join(map(str, values)), content_type="text/plain")


@api_view(["POST"])
def acknowledge(request):
    scope = ea_scope(request)
    if not scope:
        return Response({"detail": "Unauthorized."}, status=403)
    state = request.data.get("state")
    command_id = request.data.get("id")
    if type(command_id) is not int or not 0 < command_id < 2**63 or state not in ("FILLED", "REJECTED", "UNKNOWN"):
        return Response({"detail": "Invalid order result."}, status=422)
    result = {key: str(request.data.get(key, ""))[:64] for key in ("retcode", "deal", "price", "volume")}
    if state == "FILLED" and (result["retcode"] != "10009" or not re.fullmatch(r"[1-9][0-9]{0,19}", result["deal"])):
        return Response({"detail": "Missing confirmed broker deal."}, status=422)
    with connection() as conn:
        row = conn.execute("""
            UPDATE manual_entry_command SET state=%s,result=%s
            WHERE id=%s AND account=%s AND server=%s AND state='CLAIMED' RETURNING id
        """, (state, Jsonb(result), command_id, *scope[:2])).fetchone()
    return Response({"accepted": bool(row)}, status=200 if row else 409)
