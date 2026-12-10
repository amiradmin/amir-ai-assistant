"""Transactional coordination and staging for authenticated recovery pages."""
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from assistant.data_repair.offset_registry import OffsetPeriod, SYMBOL, UTC
from assistant.data_repair.reference_archive import aggregate
from assistant.data_repair.utc_normalizer import MINUTES
from assistant.data_repair.validator import matches
from assistant.system_heartbeat import snapshot as system_snapshot, boot_id
from assistant.recovery import (
    HEARTBEAT, NATIVE_SOURCE, PAGE_BARS, SETTLE, Page, bootstrap, ceil_grid, compare_original,
    coverage_with_ranges, floor_grid, next_page, normalize_page, offset_at, utc_end, utc_start,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS recovery_peer (
    id int PRIMARY KEY CHECK(id=1), last_contact timestamptz, connected boolean NOT NULL DEFAULT false,
    boot_id text, last_sync timestamptz, pending_tf text, pending_from timestamptz, pending_to timestamptz
);
INSERT INTO recovery_peer(id) VALUES(1) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS recovery_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at timestamptz NOT NULL, observed_at timestamptz NOT NULL, kind text NOT NULL
);
CREATE TABLE IF NOT EXISTS recovery_cursor (
    timeframe text PRIMARY KEY, next_open timestamptz NOT NULL, last_verified_candle timestamptz
);
CREATE TABLE IF NOT EXISTS recovery_pages (
    timeframe text NOT NULL, start_open timestamptz NOT NULL, end_open timestamptz NOT NULL,
    digest text NOT NULL, received_at timestamptz NOT NULL, offset_minutes int NOT NULL,
    offset_evidence text NOT NULL, recovered int NOT NULL, missing int NOT NULL,
    unresolved int NOT NULL, closures int NOT NULL, history_available boolean NOT NULL, PRIMARY KEY(timeframe,start_open,end_open)
);
ALTER TABLE recovery_pages ADD COLUMN IF NOT EXISTS gap_ranges jsonb NOT NULL DEFAULT '[]';
CREATE INDEX IF NOT EXISTS recovery_pages_retry ON recovery_pages(received_at)
    WHERE missing + unresolved > 0;
CREATE TABLE IF NOT EXISTS recovery_conflicts (
    timeframe text NOT NULL, utc_open timestamptz NOT NULL, first_seen timestamptz NOT NULL,
    PRIMARY KEY(timeframe,utc_open)
);
CREATE TABLE IF NOT EXISTS recovery_native_bars (
    timeframe text NOT NULL, utc_open timestamptz NOT NULL, server_open bigint NOT NULL,
    open double precision NOT NULL, high double precision NOT NULL, low double precision NOT NULL,
    close double precision NOT NULL, tick_volume bigint NOT NULL, spread int NOT NULL,
    grid text NOT NULL CHECK(grid IN ('broker_h4','broker_native')),
    source text NOT NULL CHECK(source='mt5_copyrates_recovery'), received_at timestamptz NOT NULL,
    PRIMARY KEY(timeframe,utc_open)
);
"""
RETRY_AGE = timedelta(minutes=5)
DECISION_TFS = ("H1", "M15", "M5")


def db_now(conn):
    return conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def lock_peer(conn):
    conn.row_factory = dict_row
    return conn.execute("SELECT * FROM recovery_peer WHERE id=1 FOR UPDATE").fetchone()


def contact(conn, peer, connected, now, host_boot):
    last = peer["last_contact"]
    if last:
        if host_boot and peer["boot_id"] and host_boot != peer["boot_id"]:
            kind = "host_restart"
        elif now - last > HEARTBEAT:
            kind = "transport_interruption"
        elif connected != peer["connected"]:
            kind = "mt5_reconnected" if connected else "mt5_disconnected"
        else:
            kind = None
        if kind:
            conn.execute("INSERT INTO recovery_events(started_at,observed_at,kind) VALUES(%s,%s,%s)",
                         (last, now, kind))
    conn.execute("UPDATE recovery_peer SET last_contact=%s,connected=%s,boot_id=%s WHERE id=1",
                 (now, connected, host_boot))
    return {**peer, "last_contact": now, "connected": connected, "boot_id": host_boot}


def seed_cursors(conn, now, periods):
    existing = cursors(conn)
    anchors = {}
    if len(existing) < len(MINUTES) and conn.execute(
        "SELECT to_regclass('data_repair_evidence') AS table_name"
    ).fetchone()["table_name"]:
        anchors = {row["timeframe"]: row["anchor"] for row in conn.execute(
            """SELECT timeframe,max(utc_time) AS anchor FROM data_repair_evidence
               WHERE current AND verdict IN ('historical_match','verified_corrected_reference','verified_h4_candidate')
               GROUP BY timeframe"""
        )}
    for tf in MINUTES.keys() - existing.keys():
        anchor = anchors.get(tf)
        if anchor and (not (period := offset_at(periods, anchor)) or floor_grid(anchor, tf, period) != anchor):
            anchor = None
        if start := bootstrap(now, tf, periods, anchor):
            conn.execute("INSERT INTO recovery_cursor VALUES(%s,%s,%s)", (tf, start, anchor))


def cursors(conn):
    return {r["timeframe"]: r for r in conn.execute("SELECT * FROM recovery_cursor")}


def existing_page(tf, start, end, now, periods):
    if (period := offset_at(periods, start)) is None:
        return None
    step = timedelta(minutes=MINUTES[tf])
    if (not start < end <= min(utc_end(period), now - SETTLE) or end - start > PAGE_BARS * step
            or floor_grid(start, tf, period) != start or floor_grid(end, tf, period) != end):
        return None
    return Page(tf, start, end, period)


def h4_backfill(conn, now, periods):
    """Scan covered broker clock spans independently of the legacy H4 cursor."""
    earliest = now - timedelta(days=21)
    scanned = list(conn.execute(
        """SELECT start_open,end_open,offset_minutes FROM recovery_pages
           WHERE timeframe='H4' AND end_open > %s ORDER BY start_open""", (earliest,)
    ))
    for period in periods:
        start = ceil_grid(max(earliest, utc_start(period)), "H4", period)
        end = floor_grid(min(now - SETTLE, utc_end(period)), "H4", period)
        for previous in scanned:
            if previous["offset_minutes"] != period.minutes or previous["end_open"] <= start:
                continue
            if previous["start_open"] > start:
                end = min(end, previous["start_open"])
                break
            start = previous["end_open"]
        if start < end:
            return Page("H4", start, min(end, start + PAGE_BARS * timedelta(hours=4)), period)
    return None


def take_request(conn, peer, now, periods, repair_h4=False):
    if not peer["connected"]:
        return None
    if peer["pending_tf"]:
        pending = existing_page(peer["pending_tf"], peer["pending_from"], peer["pending_to"], now, periods)
        if pending:
            return pending
        conn.execute("UPDATE recovery_peer SET pending_tf=NULL,pending_from=NULL,pending_to=NULL WHERE id=1")
    # An unscanned H4 range can be recovered in a few pages even when the
    # minute cursor has days of backlog. Finish any outstanding page first.
    page = h4_backfill(conn, now, periods) if repair_h4 else None
    if page is None:
        rows = cursors(conn)
        page = next((p for tf in MINUTES if tf in rows
                     and (p := next_page(tf, rows[tf]["next_open"], now, periods))), None)
    if page is None:
        for retry in conn.execute("""SELECT timeframe,start_open,end_open FROM recovery_pages
                   WHERE missing+unresolved>0 AND received_at < %s ORDER BY received_at LIMIT 50""",
                                  (now - RETRY_AGE,)):
            page = existing_page(retry["timeframe"], retry["start_open"], retry["end_open"], now, periods)
            if page:
                break
    if page:
        conn.execute("UPDATE recovery_peer SET pending_tf=%s,pending_from=%s,pending_to=%s WHERE id=1",
                     (page.timeframe, page.start, page.end))
    return page


def stage(conn, page, originals, now, calendar):
    old_rows = conn.execute(
        """SELECT * FROM recovery_native_bars WHERE timeframe=%s AND utc_open >= %s AND utc_open < %s""",
        (page.timeframe, page.start, page.end),
    )
    staged = {r["utc_open"]: ((r["open"], r["high"], r["low"], r["close"]), r["tick_volume"], r["spread"])
              for r in old_rows}
    canonical = {}
    if page.timeframe != "H4":
        canonical = {r["time"]: (r["open"], r["high"], r["low"], r["close"]) for r in conn.execute(
            """SELECT time,open,high,low,close FROM market_bars WHERE symbol=%s AND timeframe=%s
               AND time >= %s AND time < %s AND source IN ('historical_csv','ea_utc')""",
            (SYMBOL, page.timeframe, page.start, page.end),
        )}
    conflict = {r["utc_open"] for r in conn.execute(
        """SELECT utc_open FROM recovery_conflicts
           WHERE timeframe=%s AND utc_open >= %s AND utc_open < %s""",
        (page.timeframe, page.start, page.end),
    )}
    conflict.update(
        timestamp for timestamp, original in originals.items()
        if (timestamp in staged and not compare_original(original, staged[timestamp])) or
           (timestamp in canonical and not matches(original[0], canonical[timestamp]))
    )
    minute_buckets = defaultdict(list)
    if page.timeframe != "M1":
        for row in conn.execute(
            """SELECT utc_open,open,high,low,close FROM recovery_native_bars b
               WHERE timeframe='M1' AND utc_open >= %s AND utc_open < %s
               AND NOT EXISTS (SELECT 1 FROM recovery_conflicts c WHERE c.timeframe='M1' AND c.utc_open=b.utc_open)
               ORDER BY utc_open""",
            (page.start, page.end),
        ):
            stamp = floor_grid(row["utc_open"], page.timeframe, page.period)
            minute_buckets[stamp].append((row["open"], row["high"], row["low"], row["close"]))
        conflict.update(stamp for stamp, original in {**staged, **originals}.items()
                        if len(minute_buckets[stamp]) == MINUTES[page.timeframe]
                        and not matches(original[0], aggregate(minute_buckets[stamp])))
    # Treat a native candle inside an explicitly closed bucket as contradictory.
    conflict.update(t for t in (staged.keys() | originals.keys())
                    if all(calendar.state(t + timedelta(minutes=i)) == "closed"
                           for i in range(MINUTES[page.timeframe])))
    staged = {**staged, **{t: payload for t, payload in originals.items() if t not in conflict}}
    new_rows = [
        (page.timeframe, t, int((t + page.offset).timestamp()), *prices, volume, spread,
         "broker_h4" if page.timeframe == "H4" else "broker_native", NATIVE_SOURCE, now)
        for t, (prices, volume, spread) in originals.items() if t not in conflict
    ]
    with conn.cursor() as cursor:
        if conflict:
            cursor.executemany("INSERT INTO recovery_conflicts VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                               [(page.timeframe, t, now) for t in conflict])
        if new_rows:
            cursor.executemany(
                """INSERT INTO recovery_native_bars VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT(timeframe,utc_open) DO NOTHING""", new_rows,
            )
    witnessed = set(canonical)
    witnessed.update(t for t, prices in minute_buckets.items() if prices)
    missing, unresolved, closures, ranges = coverage_with_ranges(page, staged, calendar, witnessed, conflict)
    return len(staged.keys() - conflict), missing, unresolved, closures, ranges, max(staged.keys() - conflict, default=None)


def digest_bars(bars):
    raw = json.dumps(sorted(bars, key=lambda r: r["server_time"]), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def submit(conn, peer, data, now, periods, calendar):
    tf = data["timeframe"]
    period = next((p for p in periods if p.minutes == data["offset_minutes"]
                   and p.start.timestamp() <= data["start"] < data["end"] <= p.end.timestamp()), None)
    if not period:
        raise ValueError("Unverified page offset or range")
    offset = timedelta(minutes=period.minutes)
    start, end = [datetime.fromtimestamp(data[k], UTC) - offset for k in ("start", "end")]
    page = existing_page(tf, start, end, now, periods)
    if not page or page.period != period:
        raise ValueError("Unverified candle boundary or page range")
    digest = digest_bars(data["bars"]) + (":available" if data["history_available"] else ":unavailable")
    if (tf, start, end) != (peer["pending_tf"], peer["pending_from"], peer["pending_to"]):
        old = conn.execute("""SELECT digest FROM recovery_pages
                            WHERE timeframe=%s AND start_open=%s AND end_open=%s""", (tf, start, end)).fetchone()
        if old and old["digest"] == digest:
            return "duplicate"
        raise ValueError("This page was not requested")
    originals = normalize_page(page, data["bars"])
    count, missing, unresolved, closures, ranges, last_verified = stage(conn, page, originals, now, calendar)
    conn.execute(
        """INSERT INTO recovery_pages VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT(timeframe,start_open,end_open) DO UPDATE SET
               digest=EXCLUDED.digest, received_at=EXCLUDED.received_at, offset_minutes=EXCLUDED.offset_minutes,
               offset_evidence=EXCLUDED.offset_evidence, recovered=EXCLUDED.recovered, missing=EXCLUDED.missing,
               unresolved=EXCLUDED.unresolved, closures=EXCLUDED.closures,history_available=EXCLUDED.history_available,
               gap_ranges=EXCLUDED.gap_ranges""",
        (tf, start, end, digest, now, period.minutes, period.evidence, count, missing, unresolved, closures,
         data["history_available"], Jsonb(ranges)),
    )
    conn.execute(
        """INSERT INTO recovery_cursor(timeframe,next_open,last_verified_candle) VALUES(%s,%s,%s)
           ON CONFLICT(timeframe) DO UPDATE SET
             next_open=greatest(recovery_cursor.next_open,EXCLUDED.next_open),
             last_verified_candle=greatest(recovery_cursor.last_verified_candle,EXCLUDED.last_verified_candle)""",
        (tf, end, last_verified),
    )
    conn.execute("UPDATE recovery_peer SET pending_tf=NULL,pending_from=NULL,pending_to=NULL WHERE id=1")
    return "staged"


def status(conn, periods, now=None, window=None, clock=None, reviewed_reopen=None):
    conn.row_factory = dict_row
    default = {"state": "OFFLINE", "blocking_reason": "waiting_for_mt5", "connection": "waiting_for_mt5", "ready": False,
               "dry_run": True, "timeframes": {}, "last_successful_sync": None, "scan_complete": False}
    if not conn.execute("SELECT to_regclass('recovery_peer') AS table_name").fetchone()["table_name"]:
        return default
    now = now or db_now(conn)
    peer = conn.execute("SELECT * FROM recovery_peer WHERE id=1").fetchone()
    rows = cursors(conn)
    totals = {r["timeframe"]: r for r in conn.execute(
        """SELECT timeframe,sum(recovered) AS recovered,sum(missing) AS missing,
                  sum(unresolved) AS unresolved,sum(closures) AS closures,
                  count(*) FILTER (WHERE NOT history_available AND missing+unresolved>0) AS unavailable_pages
           FROM recovery_pages GROUP BY timeframe"""
    )}
    clock = clock or {}
    confirmed = clock.get("last_confirmed")
    live_fresh = (confirmed is not None and clock.get("reason") == "verified"
                  and timedelta() <= now - confirmed <= HEARTBEAT)
    current = offset_at(periods, now - SETTLE)
    # A fresh point proves the current offset for reporting and calculating the
    # desired target. Only the persisted, fully observed minutes can be paged.
    if current is None and live_fresh:
        current = OffsetPeriod(now, now, clock["sample_offset"], "live_verified", "Fresh live clock point")
    latest_verified_end = max((utc_end(p) for p in periods), default=None)
    frames = {}
    for tf in MINUTES:
        row = rows.get(tf, {})
        end = floor_grid(now - SETTLE, tf, current) if current else None
        start = row.get("next_open")
        last = row.get("last_verified_candle")
        values = {k: 0 for k in ("recovered", "missing", "unresolved", "closures", "unavailable_pages")}
        values.update({k: int(v) for k, v in totals.get(tf, {}).items() if k != "timeframe"})
        gap_rows = conn.execute(
            """SELECT slot FROM recovery_pages p CROSS JOIN LATERAL
                    jsonb_array_elements(coalesce(to_jsonb(p)->'gap_ranges','[]')) AS slot
               WHERE timeframe=%s AND missing + unresolved > 0
               ORDER BY start_open DESC LIMIT 5""", (tf,),
        ) if values["missing"] or values["unresolved"] else []
        frames[tf] = {**values, "gap_ranges": [gap["slot"] for gap in gap_rows], "next_open": start, "target_open": end, "last_verified_candle": last,
                      "caught_up": end is not None and start is not None and start >= end,
                      "fresh": end is not None and last is not None and last >= end - timedelta(minutes=MINUTES[tf])}
    last_contact = peer["last_contact"]
    fresh = last_contact is not None and timedelta() <= now - last_contact <= HEARTBEAT
    connection = ("waiting_for_mt5" if last_contact is None else "contact_stale" if not fresh
                  else "connected" if peer["connected"] else "mt5_disconnected")
    unresolved = any(row["missing"] or row["unresolved"] for row in frames.values())
    scanned = all(r["caught_up"] for r in frames.values())
    synced = scanned and not unresolved and connection == "connected"
    closed = bool(reviewed_reopen or (window and window.close <= now < window.reopen
                  and not (live_fresh and confirmed >= window.close)))
    system = system_snapshot(conn, now)
    if connection != "connected":
        state, reason = "OFFLINE", connection
    elif (system.get("heartbeat") or {}).get("stale"):
        state, reason = "OFFLINE", "system_heartbeat_stale"
    elif closed:
        state, reason = "MARKET_CLOSED", "reviewed_broker_closure" if reviewed_reopen else "broker_weekend_schedule"
    elif clock.get("reason") == "live_tick_conflicts_with_reviewed_offset":
        state, reason = "OFFSET_UNVERIFIED", clock["reason"]
    elif current is None or (current.status == "live_verified" and not live_fresh):
        state, reason = "OFFSET_UNVERIFIED", clock.get("reason") or "historical_offset_not_reviewed"
        if reason == "verified":
            reason = "waiting_for_fresh_ticks_or_reviewed_history"
    elif any(r["next_open"] and not r["caught_up"]
             and not (r["next_open"] == latest_verified_end and now - latest_verified_end <= 2 * HEARTBEAT)
             and not next_page(tf, r["next_open"], now, periods) for tf, r in frames.items()):
        state, reason = "OFFSET_UNVERIFIED", "historical_offset_or_grid_gap"
    elif not scanned:
        state, reason = "RECOVERING", "pending_backfill_pages"
    elif unresolved:
        state, reason = "RECOVERING", "unresolved_candle_coverage"
    elif not all(frames[tf]["fresh"] for tf in DECISION_TFS):
        state, reason = "RECOVERING", "waiting_for_fresh_closed_candles"
    else:
        state, reason = "LIVE_READY", None
    return {**default, "state": state, "connection": connection, "ready": state == "LIVE_READY",
            "scan_complete": synced and state not in ("OFFLINE", "MARKET_CLOSED", "OFFSET_UNVERIFIED"),
            "blocking_reason": reason, "market_closed": closed,
            "scheduled_reopen_utc": reviewed_reopen or (window.reopen if window else None),
            "utc_clock": {"status": clock.get("reason"), "last_confirmed": confirmed,
                          "offset_minutes": current.minutes if current else None},
            "last_contact": last_contact, "last_successful_sync": peer["last_sync"], "timeframes": frames,
            "system": system,
            "recent_interruptions": list(conn.execute(
                """SELECT started_at,observed_at,kind,
                          floor(extract(epoch FROM observed_at-started_at))::bigint AS duration_seconds
                   FROM recovery_events ORDER BY id DESC LIMIT 5"""))}


def update_sync(conn, periods, now, window=None, clock=None, reviewed_reopen=None):
    if status(conn, periods, now, window, clock, reviewed_reopen)["scan_complete"]:
        conn.execute("UPDATE recovery_peer SET last_sync=%s WHERE id=1", (now,))


def analysis_bars(conn, timeframe):
    return list(reversed(conn.execute(
        """SELECT extract(epoch FROM utc_open)::bigint AS time,open,high,low,close,spread,source,
                  server_open, utc_open
           FROM recovery_native_bars b WHERE timeframe=%s AND grid='broker_native'
           AND NOT EXISTS (SELECT 1 FROM recovery_conflicts c WHERE c.timeframe=b.timeframe AND c.utc_open=b.utc_open)
           ORDER BY utc_open DESC LIMIT 60""",
        (timeframe,),
    ).fetchall()))
