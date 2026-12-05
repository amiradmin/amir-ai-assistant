"""Persist bounded live clock evidence and corroborated dated market closures."""
from datetime import datetime, timedelta

from assistant.data_repair.offset_registry import OffsetPeriod
from assistant.data_repair.session_calendar import Calendar, M1
from assistant.data_repair.validator import matches
from assistant.recovery import ceil_grid, floor_grid, offset_at, utc_end, utc_start
from assistant.recovery_clock import REOPEN_GRACE, broker_weekend, next_sample, same_session_bridge, synchronized, tick_offset

CLOCK_SCHEMA = """
CREATE TABLE IF NOT EXISTS recovery_clock (
    id int PRIMARY KEY CHECK(id=1), sample_at timestamptz, sample_raw bigint,
    sample_offset int, sample_count int NOT NULL DEFAULT 0, first_tick_utc timestamptz, last_confirmed timestamptz,
    reason text NOT NULL DEFAULT 'waiting_for_fresh_broker_ticks'
);
INSERT INTO recovery_clock(id) VALUES(1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS recovery_live_offsets (
    start_at timestamptz PRIMARY KEY, end_at timestamptz NOT NULL, offset_minutes int NOT NULL
);
CREATE TABLE IF NOT EXISTS recovery_verified_closures (
    start_at timestamptz PRIMARY KEY, end_at timestamptz NOT NULL
);
"""


def evidence_periods(conn, reviewed):
    """Combine contiguous equal offsets and never supersede reviewed evidence."""
    periods = list(reviewed)
    if not conn.execute("SELECT to_regclass('recovery_live_offsets') AS name").fetchone()["name"]:
        return reviewed
    for row in conn.execute("SELECT start_at,end_at,offset_minutes FROM recovery_live_offsets ORDER BY start_at"):
        start, end = row["start_at"], row["end_at"]
        shift = timedelta(minutes=row["offset_minutes"])
        additions = [(start, end)]
        for fixed in reviewed:
            remaining = []
            for a, b in additions:
                x, y = utc_start(fixed), utc_end(fixed)
                if x >= b or y <= a:
                    remaining.append((a, b))
                else:
                    if a < x:
                        remaining.append((a, x))
                    if y < b:
                        remaining.append((y, b))
            additions = remaining
        periods.extend(OffsetPeriod(a + shift, b + shift, row["offset_minutes"], "live_verified",
                                    "Advancing native ticks against synchronized Ubuntu UTC")
                       for a, b in additions)
    merged = []
    for period in sorted(periods, key=utc_start):
        if merged and merged[-1].minutes == period.minutes and utc_end(merged[-1]) >= utc_start(period):
            previous = merged[-1]
            # Preserve the reviewed historical anchor used to qualify the Friday candle.
            merged[-1] = OffsetPeriod(previous.start, max(previous.end, period.end), period.minutes,
                                      "live_verified", "Reviewed evidence and/or advancing native ticks")
        elif not merged or utc_end(merged[-1]) <= utc_start(period):
            merged.append(period)
    return tuple(merged)


def broker_sessions(conn, now):
    if not conn.execute("SELECT to_regclass('ea_market_probe') AS name").fetchone()["name"]:
        return []
    probe = conn.execute("""SELECT received_at,payload FROM ea_market_probe
                         WHERE id=1 AND received_at >= %s""", (now - timedelta(days=4),)).fetchone()
    if not probe:
        return []
    payload = probe["payload"]
    if (payload.get("symbol"), payload.get("server")) != ("XAUUSD_l", "LiteFinance-MT5-Live"):
        return []
    return payload.get("sessions", [])


def weekend(conn, periods, now, sessions=None):
    if sessions is None:
        sessions = broker_sessions(conn, now)
    if not sessions:
        return None
    # Native final minute must corroborate an independent historical price at that time.
    rows = conn.execute("""
        SELECT b.utc_open,b.server_open,b.open,b.high,b.low,b.close,
               m.open AS mo,m.high AS mh,m.low AS ml,m.close AS mc
        FROM recovery_native_bars b JOIN market_bars m ON m.time=b.utc_open
        WHERE b.timeframe='M1' AND m.timeframe='M1' AND m.symbol='XAUUSD_l'
          AND m.source='historical_csv' AND b.utc_open >= %s AND b.utc_open < %s
          AND extract(isodow FROM to_timestamp(b.server_open) AT TIME ZONE 'UTC')=5
          AND NOT EXISTS (SELECT 1 FROM recovery_conflicts c WHERE c.timeframe='M1' AND c.utc_open=b.utc_open)
        ORDER BY b.utc_open DESC LIMIT 10""", (now - timedelta(days=4), now))
    for row in rows:
        at = row["utc_open"]
        period = offset_at(periods, at)
        if (period is not None and row["server_open"] == int(at.timestamp()) + 60 * period.minutes
                and matches(tuple(row[k] for k in ("open","high","low","close")),
                            tuple(row[k] for k in ("mo","mh","ml","mc")))):
            window = broker_weekend(period, at, sessions)
            if window and window.close <= now <= window.reopen + REOPEN_GRACE:
                return window
    return None


def observed_calendar(conn, base, window):
    closed = [(row["start_at"], row["end_at"], "closed") for row in conn.execute(
        "SELECT start_at,end_at FROM recovery_verified_closures ORDER BY start_at DESC"
    )]
    if window and window.prior_end > window.close:
        closed.append((window.close, min(window.prior_end, window.reopen), "closed"))
    return Calendar((*base.records, *closed))


def clock_state(conn):
    if not conn.execute("SELECT to_regclass('recovery_clock') AS name").fetchone()["name"]:
        return {"reason": "waiting_for_fresh_broker_ticks", "last_confirmed": None, "sample_offset": None}
    return conn.execute("SELECT * FROM recovery_clock WHERE id=1").fetchone()


def observe(conn, tick, now, reviewed, window, sessions=()):
    state = clock_state(conn)
    reviewed_now = offset_at(reviewed, now)
    minutes, reason = tick_offset(now, tick, synchronized())
    if reviewed_now and minutes and reviewed_now.minutes != minutes:
        minutes, reason = None, "live_tick_conflicts_with_reviewed_offset"
    if minutes is None:
        conn.execute("UPDATE recovery_clock SET reason=%s WHERE id=1", (reason,))
        return
    count = next_sample(state if state.get("sample_at") else None, now, tick["server_msc"], minutes)
    if count is None:
        return
    raw_utc = datetime.fromtimestamp(tick["server_msc"] / 1000 - 60 * minutes, now.tzinfo)
    first_tick = raw_utc if count == 1 else state["first_tick_utc"]
    conn.execute(
        """UPDATE recovery_clock SET sample_at=%s,sample_raw=%s,sample_offset=%s,sample_count=%s,
           first_tick_utc=%s,reason=%s WHERE id=1""",
        (now, tick["server_msc"], minutes, count, first_tick,
         "verified" if count >= 2 else "awaiting_distinct_broker_ticks"),
    )
    if count < 2:
        return
    conn.execute("UPDATE recovery_clock SET last_confirmed=%s WHERE id=1", (now,))
    if reviewed_now is not None:
        return
    proof = OffsetPeriod(now, now + M1, minutes, "live_verified", "Synchronized UTC tick")
    start = ceil_grid(first_tick, "M1", proof)
    end = floor_grid(raw_utc, "M1", proof)
    lower = window.prior_end if (window and window.offset == minutes and window.close <= window.prior_end
                                and window.prior_end <= window.reopen <= first_tick <= now <= window.reopen + REOPEN_GRACE) else None
    if lower is not None:
        start = lower
        conn.execute("""INSERT INTO recovery_verified_closures VALUES(%s,%s)
                        ON CONFLICT(start_at) DO NOTHING""", (window.close, window.reopen))
    if end <= start:
        return
    current = conn.execute("SELECT * FROM recovery_live_offsets ORDER BY end_at DESC LIMIT 1").fetchone()
    if (current and current["offset_minutes"] == minutes
            and same_session_bridge(current["end_at"], first_tick, minutes, sessions)):
        conn.execute("UPDATE recovery_live_offsets SET end_at=greatest(end_at,%s) WHERE start_at=%s",
                     (end, current["start_at"]))
    elif current and current["offset_minutes"] == minutes and current["start_at"] <= start <= current["end_at"]:
        conn.execute("UPDATE recovery_live_offsets SET end_at=greatest(end_at,%s) WHERE start_at=%s",
                     (end, current["start_at"]))
    elif current is None or start >= current["end_at"]:
        conn.execute("INSERT INTO recovery_live_offsets VALUES(%s,%s,%s)", (start, end, minutes))
