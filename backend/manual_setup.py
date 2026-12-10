"""Timescale persistence and read-only API for manual setups."""
from dataclasses import asdict
from datetime import datetime, timezone
from math import isclose
import logging
import os
from threading import Thread
import time

from psycopg import Error
from psycopg.types.json import Jsonb
from rest_framework.decorators import api_view
from rest_framework.response import Response

from assistant.data_repair.offset_registry import BROKER
from assistant.gemini.evidence import litefinance_session_gap
from assistant.manual_setup import (
    ACTIONS, STRATEGY, SYMBOL, TERMINAL, Policy, advance, check_bars, new_setup,
    observe, transition, valid_price,
)
from assistant.timescale_store import connection, fetch_bars
from .h4_feed import POLICY as H4_POLICY
from .fed_release import Feed, guard_setup

LOG = logging.getLogger(__name__)
DIRECTION_THRESHOLD = 20
PROVIDERS = {"gemini": "Gemini", "groq": "Groq", "cloudflare": "Cloudflare"}


def settings():
    fields = {
        "retest_atr": "RETEST_ATR", "entry_atr": "ENTRY_ATR",
        "stop_atr": "STOP_ATR", "max_spread_atr": "MAX_SPREAD_ATR",
        "min_reward_risk": "MIN_RR", "ttl": "TTL_SECONDS", "extra_cost": "EXTRA_COST",
    }
    return Policy(**{
        key: float(os.environ["MANUAL_SETUP_" + suffix])
        for key, suffix in fields.items() if os.getenv("MANUAL_SETUP_" + suffix)
    })


def quote_and_specification(conn, now):
    rows = conn.execute("SELECT received_at,payload FROM ea_snapshot LIMIT 2").fetchall()
    if len(rows) != 1:
        return None, None, "A single broker telemetry source is required"
    received, quote = rows[0]
    if quote["symbol"] != SYMBOL or quote["server"] != BROKER:
        return None, None, "Broker telemetry does not match the verified market feed"
    if (not quote["connected"] or not 0 <= now - received.timestamp() <= 45
            or not 0 <= now - quote["quote_time"] <= 30):
        return None, None, "Broker quote is disconnected, stale or has an invalid timestamp"
    if not all(valid_price(quote[key]) for key in ("bid", "ask")) or quote["ask"] <= quote["bid"]:
        return None, None, "Broker spread is unavailable or invalid"

    if not conn.execute("SELECT to_regclass('ea_market_probe')").fetchone()[0]:
        return quote, None, "Broker specification is unavailable"
    row = conn.execute("SELECT received_at,payload FROM ea_market_probe WHERE id=1").fetchone()
    if not row or not 0 <= now - row[0].timestamp() <= 300:
        return quote, None, "Broker specification is stale or unavailable"
    spec = row[1]
    if any(quote[key] != spec[key] for key in ("symbol", "server", "currency")):
        return quote, None, "Broker specification and quote identity differ"
    keys = ("tick_size", "tick_value_loss", "point", "contract_size",
            "volume_min", "volume_max", "volume_step")
    if not all(valid_price(spec.get(key)) for key in keys) or spec["volume_max"] < spec["volume_min"]:
        return quote, None, "Broker specification is incomplete"
    return quote, {key: spec[key] for key in (*keys, "currency", "stops_level")}, None


def candidate(report, now, policy, bars, hourly, provider="gemini"):
    name = PROVIDERS[provider]
    if not report:
        return None, {}, f"No saved {name} report"
    stamp, payload = report
    frames = payload.get("timeframes", {})
    scores = {tf: frames.get(tf, {}).get("score") for tf in ("M15", "H1", "H4")}
    if payload.get("provider") != provider or payload.get("evidence", {}).get("symbol") != SYMBOL:
        return None, scores, f"{name} report provenance or symbol is unavailable"
    if not 0 <= now - stamp.timestamp() < policy.ttl:
        return None, scores, f"Saved {name} report has expired"
    if not all(type(scores[tf]) is int and frames[tf].get("evidence_status") == "AVAILABLE"
               and frames[tf].get("stale") is False and frames[tf].get("provisional") is False
               for tf in ("M15", "H1")):
        return None, scores, f"{name} M15 and H1 assessments must use fresh, verified evidence"
    if score_bias(scores) == "NEUTRAL":
        return None, scores, "M15 and H1 scores do not agree beyond the directional threshold"
    for tf, series, step in (("M15", bars, 900), ("H1", hourly, 3600)):
        as_of = datetime.fromtimestamp(series[-1]["time"] + step, timezone.utc).isoformat()
        if frames[tf].get("as_of") != as_of or series[-1]["time"] + step > stamp.timestamp():
            return None, scores, "Saved analysis does not match the latest verified closed candles"
    evidence = payload["evidence"].get("technical", {}).get("M15", {})
    buy = score_bias(scores) == "BUY"
    field = "high" if buy else "low"
    extreme = max if buy else min
    level = evidence.get("prior_20_" + field)
    if not valid_price(level) or not isclose(
        level, extreme(bar[field] for bar in bars[-21:-1]), abs_tol=0.000001, rel_tol=0
    ):
        return None, scores, f"Stored M15 range disagrees with {name} report evidence"
    return int(stamp.timestamp() * 1_000_000), scores, None


def save(conn, provider, setup):
    conn.execute(
        """INSERT INTO manual_trade_setup (provider,analysis_at,payload) VALUES (%s,%s,%s)
           ON CONFLICT (provider,analysis_at) DO UPDATE SET payload=EXCLUDED.payload""",
        (provider, setup["id"], Jsonb(setup)),
    )


def public_setup(provider, setup):
    return dict({key: value for key, value in setup.items() if key != "identity"}, provider=provider)


def score_bias(scores):
    m15, h1 = (scores.get(tf) for tf in ("M15", "H1"))
    if type(m15) is int and type(h1) is int:
        if min(m15, h1) > DIRECTION_THRESHOLD:
            return "BUY"
        if max(m15, h1) < -DIRECTION_THRESHOLD:
            return "SELL"
    return "NEUTRAL"


def h4_is_available(payload):
    h4 = payload.get("timeframes", {}).get("H4", {})
    evidence = payload.get("evidence", {}).get("technical", {}).get("H4", {})
    return (evidence.get("continuity_policy") == H4_POLICY and type(h4.get("score")) is int
            and h4.get("stale") is False and h4.get("provisional") is False)


def cycle(conn, policy, now, fed=None):
    # Serialize monitor instances across deployments and persist a complete snapshot.
    conn.execute("SELECT pg_advisory_xact_lock(847137)")
    bars = fetch_bars(conn, SYMBOL, "M15", 50)
    hourly = fetch_bars(conn, SYMBOL, "H1", 50)
    quote, spec, issue = quote_and_specification(conn, now)
    identity = [quote["account"], quote["server"], quote["currency"]] if quote else None
    for name, series, step in (("M15", bars, 900), ("H1", hourly, 3600)):
        bar_issue = check_bars(series[-50:], step, now, litefinance_session_gap)
        if issue is None:
            if bar_issue:
                issue = f"{name}: {bar_issue}"
            else:
                candle_open = datetime.fromtimestamp(series[-1]["time"], timezone.utc)
                closed_at = datetime.fromtimestamp(series[-1]["time"] + step, timezone.utc)
                receipt = conn.execute(
                    """SELECT received_at FROM market_ingestion_events
                        WHERE symbol=%s AND timeframe=%s AND candle_open=%s
                        AND received_at >= %s ORDER BY received_at DESC LIMIT 1""",
                    (SYMBOL, name, candle_open, closed_at),
                ).fetchone()
                if not receipt or receipt[0].timestamp() > now:
                    issue = f"{name}: No receipt proving the latest candle was stored after close"

    if policy.extra_cost is None and issue is None:
        issue = "Configure round-trip slippage and commission in price units"
    for provider in PROVIDERS:
        update_provider(conn, provider, policy, now, bars, hourly, quote, spec, identity, issue, fed)


def update_provider(conn, provider, policy, now, bars, hourly, quote, spec, identity, issue, fed=None):
    row = conn.execute(
        "SELECT payload FROM manual_trade_setup WHERE provider=%s ORDER BY analysis_at DESC LIMIT 1",
        (provider,),
    ).fetchone()
    setup = row[0] if row else None
    # Provider keys are allowlisted above and map to the existing saved-report tables.
    report = conn.execute(
        f"SELECT created_at,payload FROM {provider}_skill_reports ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if setup and setup["status"] not in TERMINAL:
        frozen = Policy(**setup["policy"])
        if identity and setup["identity"] != identity:
            transition(setup, "SETUP_INVALIDATED", now, "Broker account identity changed")
        if not issue and quote["ask"] - quote["bid"] > setup["atr"] * frozen.max_spread_atr:
            issue = "Live spread exceeds the configured ATR limit"
        advance(setup, now, bars, hourly, quote, spec, frozen, issue)
        save(conn, provider, setup)
        candidate_reason = None
    elif issue is None:
        report_id, scores, candidate_reason = candidate(report, now, policy, bars, hourly, provider)
        if report_id and (setup is None or (
            report_id > setup["id"] and bars[-1]["time"] > setup["seed_candle"]
        )):
            proposed = new_setup(report[0].timestamp(), scores, bars, policy, now)
            if proposed["atr"] <= 0 or quote["ask"] - quote["bid"] > proposed["atr"] * policy.max_spread_atr:
                issue = "Live spread exceeds the configured ATR limit or ATR is zero"
            else:
                setup = dict(proposed, id=report_id, policy=asdict(policy), identity=identity,
                             analysis_at=report[0].timestamp(), h4_available=h4_is_available(report[1]))
                transition(setup, "WAIT_FOR_BREAKOUT", now)
                save(conn, provider, setup)
    else:
        candidate_reason = None

    if setup and setup["status"] not in TERMINAL:
        checks = setup.setdefault("data_checks", [])
        if (checks[-1]["reason"] if checks else None) != issue:
            checks.append({"at": now, "reason": issue})
            save(conn, provider, setup)

    pending = conn.execute(
        "SELECT payload FROM manual_trade_setup WHERE provider=%s AND payload->'outcome'->>'status'='OBSERVING'",
        (provider,),
    ).fetchall()
    for (record,) in pending:
        before = dict(record["outcome"])
        observe(record, quote if record["identity"] == identity else None, now)
        if before != record["outcome"]:
            save(conn, provider, record)
            if setup and setup["id"] == record["id"]:
                setup = record

    status = setup["status"] if setup else "NO_SETUP"
    if issue:
        status = "DATA_NOT_READY"
    price = quote["ask" if setup and setup["direction"] == "BUY" else "bid"] if quote else None
    zone = (setup.get("levels") or {}).get("zone") if setup else None
    recent = conn.execute(
        "SELECT payload FROM manual_trade_setup WHERE provider=%s ORDER BY analysis_at DESC LIMIT 8",
        (provider,),
    ).fetchall()
    frames = report[1].get("timeframes", {}) if report else {}
    scores = {tf: frames.get(tf, {}).get("score") for tf in ("M15", "H1")}
    report_fresh = bool(report and 0 <= now - report[0].timestamp() < policy.ttl)
    bias = score_bias(scores) if report_fresh else "NEUTRAL"
    score_evidence = {}
    for tf in scores:
        frame = frames.get(tf, {})
        score_evidence[tf] = bool(frame.get("evidence_status") == "AVAILABLE"
                                  and frame.get("stale") is False and frame.get("provisional") is False)
    payload = {
        "checked_at": now, "provider": provider, "symbol": SYMBOL, "strategy": STRATEGY, "status": status,
        "next_action": ACTIONS[status].replace("Gemini", PROVIDERS[provider]), "data_issue": issue,
        "reason": setup["reason"] if setup else candidate_reason,
        "bias": bias,
        "alignment": {
            "scores": scores, "threshold": DIRECTION_THRESHOLD,
            "report_at": report[0].timestamp() if report else None,
            "fresh": report_fresh, "verified": score_evidence,
        },
        "recent_events": [{key: item[key] for key in ("id", "direction", "events")} for (item,) in recent],
        "quote_at": quote["quote_time"] if quote else None,
        "price": price, "price_side": "Ask" if setup and setup["direction"] == "BUY" else "Bid",
        "distance": max(zone[0] - price, price - zone[1], 0) if zone and price else None,
        "analysis_at": setup["analysis_at"] if setup else report[0].timestamp() if report else None,
        "h4_available": setup["h4_available"] if setup else bool(report and h4_is_available(report[1])),
        "setup": public_setup(provider, setup) if setup else None,
        "fed_source": fed or {},
        "specification": spec if status == "ENTRY_CONFIRMED" else None,
    }
    conn.execute(
        """INSERT INTO manual_trade_monitor (provider,payload) VALUES (%s,%s)
           ON CONFLICT (provider) DO UPDATE SET payload=EXCLUDED.payload""",
        (provider, Jsonb(payload)),
    )


def monitor():
    policy = settings()
    feed = Feed()
    Thread(target=feed.run, name="fed-release-feed", daemon=True).start()
    while True:
        try:
            with connection() as conn:
                cycle(conn, policy, time.time(), feed.data)
        except Exception:
            LOG.exception("Manual setup monitor cycle failed")
        time.sleep(5)


def unavailable():
    status = "DATA_NOT_READY"
    return {"symbol": SYMBOL, "status": status, "next_action": ACTIONS[status],
            "data_issue": "Setup monitor is unavailable or its heartbeat is stale"}


@api_view(["GET"])
def current(request):
    provider = request.query_params.get("provider", "gemini")
    if provider not in PROVIDERS:
        return Response({"detail": "Unknown setup provider"}, status=422)
    try:
        with connection() as conn:
            row = conn.execute("SELECT payload FROM manual_trade_monitor WHERE provider=%s", (provider,)).fetchone()
    except Error:
        row = None
    now = time.time()
    if row and 0 <= now - row[0]["checked_at"] <= 15:
        payload = row[0]
        setup = payload.get("setup")
        if setup and setup["status"] not in TERMINAL and now >= setup["expires_at"]:
            payload.update(status="SETUP_EXPIRED", next_action=ACTIONS["SETUP_EXPIRED"], specification=None)
        if payload["quote_at"] is not None and now - payload["quote_at"] > 30:
            payload.update(status="DATA_NOT_READY", next_action=ACTIONS["DATA_NOT_READY"],
                           price=None, distance=None, specification=None, data_issue="Broker quote is stale")
        return Response(guard_setup(payload, payload.pop("fed_source", {}), now))
    return Response(unavailable(), status=503)


@api_view(["GET"])
def history(request):
    provider = request.query_params.get("provider", "gemini")
    if provider not in PROVIDERS:
        return Response({"detail": "Unknown setup provider"}, status=422)
    try:
        before = int(request.query_params.get("before", str(2**63 - 1)))
        if not 0 < before <= 2**63 - 1:
            raise ValueError
    except ValueError:
        return Response({"detail": "Invalid history cursor"}, status=422)
    with connection() as conn:
        rows = conn.execute(
            "SELECT payload FROM manual_trade_setup WHERE provider=%s AND analysis_at < %s ORDER BY analysis_at DESC LIMIT 26",
            (provider, before),
        ).fetchall()
    return Response({"setups": [public_setup(provider, row[0]) for row in rows[:25]],
                     "next_before": rows[24][0]["id"] if len(rows) > 25 else None})


if __name__ == "__main__":
    monitor()
