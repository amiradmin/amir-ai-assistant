"""Read-only publication of verified broker-native H4 data for AI analysis."""
from datetime import timedelta
import os

from psycopg.rows import dict_row

from assistant.data_repair.offset_registry import OffsetPeriod
from assistant.data_repair.session_calendar import Calendar, load_calendar
from assistant.data_repair.validator import valid_ohlc
from assistant.gemini.engine import indicators
from assistant.recovery import HEARTBEAT, NATIVE_SOURCE, SETTLE, floor_grid, offset_at, utc_end
from . import recovery_clock as clock

WIDTH = timedelta(hours=4)
MINIMUM = 50
POLICY = "VERIFIED_BROKER_H4"


def covered_closure(start, end, calendar):
    """Cover every instant of the gap with dated, undisputed closure evidence."""
    cursor = start
    for a, b, state in sorted(calendar.records):
        if state == "active" and a < end and b > start:
            return False
    for a, b, state in sorted(calendar.records):
        if state == "closed" and a <= cursor < b:
            cursor = b
        if cursor >= end:
            return True
    return False


def broker_weekend_gap(start, end, periods, sessions):
    """Recognize empty weekend buckets from the matching broker session probe."""
    before = offset_at(periods, start - timedelta(seconds=1))
    after = offset_at(periods, end)
    if not before or not after or before.minutes != after.minutes or not sessions:
        return False
    # Require known sessions on both sides of the weekend.
    if not {1, 5}.issubset({session["day"] for session in sessions}):
        return False
    shift = timedelta(minutes=before.minutes)
    first, following = start + shift, end + shift
    saturday = first.replace(hour=0, minute=0, second=0, microsecond=0)
    if first.weekday() != 5 or following > saturday + timedelta(days=2):
        return False
    for day in (saturday - timedelta(days=1), saturday, saturday + timedelta(days=1)):
        weekday = (day.weekday() + 1) % 7
        for session in sessions:
            if session["day"] != weekday:
                continue
            opening = day + timedelta(seconds=session["from"])
            closing = day + timedelta(seconds=session["to"])
            if closing <= opening:
                closing += timedelta(days=1)
            if opening < following and closing > first:
                return False
    return True


def disagrees(start, end, calendar):
    return any(state == "active" and a < end and b > start for a, b, state in calendar.records)


def page_calendar(conn, peer, periods, calendar, now):
    if peer["pending_tf"] != "H4":
        return calendar
    sessions = clock.broker_sessions(conn, now)
    slots = []
    start = peer["pending_from"]
    while start < peer["pending_to"]:
        end = start + WIDTH
        if not disagrees(start, end, calendar) and broker_weekend_gap(start, end, periods, sessions):
            slots.append((start, end, "closed"))
        start = end
    return Calendar((*calendar.records, *slots))


def continuity(rows, periods, calendar, now, expected, sessions=()):
    tail = []
    end = expected
    for row in rows:
        start = row["utc_open"]
        period = offset_at(periods, start)
        if (row["conflict"] or period is None or start + WIDTH > utc_end(period)
                or floor_grid(start, "H4", period) != start
                or row["server_open"] != int(start.timestamp()) + period.minutes * 60
                or not start + WIDTH <= row["received_at"] <= now
                or not valid_ohlc(tuple(row[k] for k in ("open", "high", "low", "close")))):
            return tail, "Conflicting or unverified native H4 candle at " + start.isoformat()
        close = start + WIDTH
        if close > now or close > end:
            return tail, "Overlapping or unclosed native H4 candle at " + start.isoformat()
        if close < end and not (covered_closure(close, end, calendar)
                                or tail and broker_weekend_gap(close, end, periods, sessions)
                                and not disagrees(close, end, calendar)):
            return tail, "Missing a verified native H4 candle before " + end.isoformat()
        tail.append(row)
        end = start
    return tail, f"Only {len(tail)} verified H4 candles are available; {MINIMUM} are required."


def evidence(conn, now, periods, include_indicators=True):
    base = {"status": "H4_RECOVERY_PENDING", "stale": True, "source": NATIVE_SOURCE,
            "continuity_policy": POLICY, "contiguous_bars": 0}
    try:
        calendar = clock.observed_calendar(conn, load_calendar(os.getenv("DATA_REPAIR_SESSION_EVIDENCE")), None)
    except (OSError, ValueError, KeyError, TypeError):
        return dict(base, reason="H4 session evidence is invalid or unavailable.")
    with conn.cursor(row_factory=dict_row) as cursor:
        state = cursor.execute(
            "SELECT reason,last_confirmed,sample_offset FROM recovery_clock WHERE id=1"
        ).fetchone()
        instant = now - SETTLE
        current = offset_at(periods, instant)
        if state and state["reason"] == "live_tick_conflicts_with_reviewed_offset":
            current = None
        elif current is None and state and state["reason"] == "verified" and state["last_confirmed"] \
                and timedelta() <= now - state["last_confirmed"] <= HEARTBEAT:
            current = OffsetPeriod(now, now, state["sample_offset"], "live_verified", "Fresh live clock point")
        if current is None:
            return dict(base, reason="Waiting for verified MT5 broker time before resolving H4 gaps.")
        expected = floor_grid(instant, "H4", current)
        rows = cursor.execute(
            """SELECT b.utc_open,extract(epoch from b.utc_open)::bigint AS time,
                      b.server_open,b.open,b.high,b.low,b.close,b.source,b.received_at,
                      c.utc_open IS NOT NULL AS conflict
                 FROM recovery_native_bars b
                 LEFT JOIN recovery_conflicts c ON c.timeframe=b.timeframe AND c.utc_open=b.utc_open
                WHERE b.timeframe='H4' AND b.grid='broker_h4'
                  AND b.utc_open < %s ORDER BY b.utc_open DESC LIMIT 100""",
            (expected,),
        ).fetchall()
    sessions = clock.broker_sessions(conn, now)
    tail, reason = continuity(rows, periods, calendar, now, expected, sessions)
    if len(tail) < MINIMUM:
        result = dict(base, contiguous_bars=len(tail), reason=reason)
        if tail:
            result["as_of"] = (tail[0]["utc_open"] + WIDTH).isoformat()
        return result
    latest_close = tail[0]["utc_open"] + WIDTH
    if not include_indicators:
        return dict(base, status="AVAILABLE", as_of=latest_close.isoformat(),
                    contiguous_bars=len(tail), stale=now - latest_close > 2 * WIDTH)
    verified = list(reversed(tail))
    # Continuity was checked above, including the exact boundaries of accepted gaps.
    return dict(indicators(verified, 240, now, scheduled_gap=lambda *_: True),
                continuity_policy=POLICY)
