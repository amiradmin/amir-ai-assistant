"""Single PostgreSQL-coordinated, dry-run data repair worker."""
import argparse
from dataclasses import asdict
from datetime import timedelta
import hashlib
import json
import logging
import os
import time

from psycopg.types.json import Jsonb

from assistant.timescale_store import connection
from .backfill_engine import evaluate
from .gap_detector import detect_gap
from .utc_normalizer import BROKER, MINUTES, SYMBOL
from .validator import stale

LOCK_KEY = 671384650291
LOG = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS data_repair_worker (
    id integer PRIMARY KEY CHECK (id=1),
    heartbeat timestamptz NOT NULL DEFAULT now(),
    status text NOT NULL DEFAULT 'starting',
    probe_status text NOT NULL DEFAULT 'no_probe',
    probe_received_at timestamptz,
    processed_probe_at timestamptz,
    last_probe_check timestamptz,
    last_sync timestamptz,
    last_gap_scan timestamptz,
    last_audit timestamptz
);
CREATE TABLE IF NOT EXISTS data_repair_evidence (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fingerprint text NOT NULL UNIQUE,
    timeframe text NOT NULL,
    server_time bigint NOT NULL,
    utc_time timestamptz,
    verdict text NOT NULL,
    current boolean NOT NULL DEFAULT true,
    details jsonb NOT NULL,
    first_seen timestamptz NOT NULL,
    last_seen timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS data_repair_evidence_verdict
    ON data_repair_evidence(verdict, id DESC);
CREATE INDEX IF NOT EXISTS data_repair_evidence_candle
    ON data_repair_evidence(timeframe, utc_time);
CREATE TABLE IF NOT EXISTS data_repair_gaps (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    timeframe text NOT NULL,
    start_time timestamptz NOT NULL,
    end_time timestamptz NOT NULL,
    missing bigint NOT NULL,
    classification text NOT NULL,
    first_seen timestamptz NOT NULL,
    last_seen timestamptz NOT NULL,
    UNIQUE(timeframe, start_time, end_time)
);
CREATE TABLE IF NOT EXISTS data_repair_audits (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scope text NOT NULL,
    started_at timestamptz NOT NULL,
    completed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    summary jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS data_repair_audits_scope ON data_repair_audits(scope, id DESC);
"""


def database_time(conn):
    return conn.execute("SELECT clock_timestamp()").fetchone()[0]


def sync_probe(writer, reader, now, processed_at):
    row = None
    if reader.execute("SELECT to_regclass('ea_market_probe')").fetchone()[0]:
        row = reader.execute("SELECT received_at,payload FROM ea_market_probe WHERE id=1").fetchone()
    if row is None:
        writer.execute("UPDATE data_repair_worker SET probe_status='no_probe', probe_received_at=NULL WHERE id=1")
        return
    received, payload = row
    if received == processed_at:
        if stale(received, now):
            writer.execute("UPDATE data_repair_worker SET probe_status='stale_probe' WHERE id=1")
        return

    status, results = evaluate(reader, payload, received, now)
    normalized = [r for r in results if r.utc_time and r.verdict not in ("invalid_ohlc", "not_closed")]
    # Conflicting quarantined prices disqualify every candidate for that candle.
    normalized_keys = {(r.timeframe, r.utc_time, r.prices) for r in normalized}
    for result in normalized:
        writer.execute(
            """UPDATE data_repair_evidence SET verdict='conflicting_probe_prices'
               WHERE timeframe=%s AND utc_time=%s AND details->'prices' <> %s
               AND verdict NOT IN ('invalid_ohlc','not_closed')""",
            (result.timeframe, result.utc_time, Jsonb(list(result.prices))),
        )
    for result in results:
        details = asdict(result)
        utc = details.pop("utc_time")
        details["comparison"] = details.pop("verdict")
        details["broker"] = BROKER
        details["symbol"] = SYMBOL
        details["reported_offset_minutes"] = payload["offset_minutes"]
        fingerprint = hashlib.sha256(json.dumps([details, str(utc), result.verdict], sort_keys=True).encode()).hexdigest()
        verdict = result.verdict
        if (result.timeframe, utc, result.prices) in normalized_keys and writer.execute(
            """SELECT 1 FROM data_repair_evidence WHERE timeframe=%s AND utc_time=%s
               AND details->'prices' <> %s AND verdict NOT IN ('invalid_ohlc','not_closed')
               LIMIT 1""", (result.timeframe, utc, Jsonb(list(result.prices))),
        ).fetchone():
            verdict = "conflicting_probe_prices"
        writer.execute(
            """UPDATE data_repair_evidence SET current=false
               WHERE timeframe=%s AND utc_time=%s AND details->'prices'=%s
               AND fingerprint<>%s AND current""",
            (result.timeframe, utc, Jsonb(list(result.prices)), fingerprint),
        )
        writer.execute(
            """INSERT INTO data_repair_evidence
               (fingerprint,timeframe,server_time,utc_time,verdict,details,first_seen,last_seen)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(fingerprint) DO UPDATE SET last_seen=EXCLUDED.last_seen,
                   verdict=EXCLUDED.verdict,current=true""",
            (fingerprint, result.timeframe, result.server_time, utc, verdict,
             Jsonb(details), received, received),
        )
    writer.execute(
        """UPDATE data_repair_worker SET probe_status=%s, probe_received_at=%s,
           processed_probe_at=%s, last_sync=CASE WHEN %s='processed' THEN %s ELSE last_sync END WHERE id=1""",
        (status, received, received, status, now),
    )


def scan(writer, reader, now, complete):
    scope = "historical" if complete else "recent"
    cutoff = None if complete else now - timedelta(days=7)
    summary = {}
    for timeframe, minutes in MINUTES.items():
        where = "WHERE symbol=%s AND timeframe=%s"
        params = (SYMBOL, timeframe)
        if cutoff is not None:
            where += " AND time >= %s"
            params += (cutoff,)
        counts = reader.execute(
            """SELECT count(*), count(*) FILTER (WHERE source='historical_csv'),
               count(*) FILTER (WHERE NOT (low > 0 AND high < 'Infinity'::float8
                    AND high >= greatest(open,close,low) AND low <= least(open,close))),
               count(*) FILTER (WHERE mod(extract(epoch FROM time), %s) <> 0),
               min(time), max(time) FROM market_bars """ + where,
            (minutes * 60, *params),
        ).fetchone()
        stats = dict(zip(("stored", "historical_csv", "invalid_ohlc", "off_utc_grid", "first_bar", "last_bar"), counts))
        for key in ("first_bar", "last_bar"):
            stats[key] = stats[key].isoformat() if stats[key] else None
        stats["gaps"] = {}
        # The ORDER BY window uses the existing (symbol,timeframe,time) key.
        with reader.cursor("repair_gaps") as cursor:
            cursor.execute(
                """SELECT previous,time FROM (
                       SELECT lag(time) OVER (ORDER BY time) AS previous,time
                       FROM market_bars """ + where + """
                   ) AS steps WHERE time-previous > make_interval(mins => %s)""",
                (*params, minutes),
            )
            for previous, following in cursor:
                gap = detect_gap(previous, following, minutes)
                stats["gaps"][gap.classification] = stats["gaps"].get(gap.classification, 0) + 1
                writer.execute(
                    """INSERT INTO data_repair_gaps
                       (timeframe,start_time,end_time,missing,classification,first_seen,last_seen)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(timeframe,start_time,end_time) DO UPDATE
                       SET last_seen=EXCLUDED.last_seen, classification=EXCLUDED.classification,
                           missing=EXCLUDED.missing""",
                    (timeframe, gap.start, gap.end, gap.missing, gap.classification, now, now),
                )
        summary[timeframe] = stats
    writer.execute(
        "INSERT INTO data_repair_audits(scope,started_at,summary) VALUES (%s,%s,%s)",
        (scope, now, Jsonb(summary)),
    )


def due(now, previous, interval):
    return previous is None or now - previous >= timedelta(seconds=interval)


def run_once(probe_seconds, gap_seconds, audit_seconds):
    with connection() as writer:
        if not writer.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
            return
        if not writer.execute("SELECT to_regclass('data_repair_worker')").fetchone()[0]:
            writer.execute(SCHEMA)
            writer.execute("INSERT INTO data_repair_worker(id) VALUES (1)")
            writer.commit()
        try:
            if not writer.execute("SELECT to_regclass('market_bars')").fetchone()[0]:
                writer.execute("UPDATE data_repair_worker SET heartbeat=clock_timestamp(),status='waiting_for_market_schema' WHERE id=1")
                return
            now = database_time(writer)
            last_check, processed, gap_at, audit_at = writer.execute(
                "SELECT last_probe_check,processed_probe_at,last_gap_scan,last_audit FROM data_repair_worker WHERE id=1"
            ).fetchone()
            writer.execute("UPDATE data_repair_worker SET heartbeat=%s,status='running' WHERE id=1", (now,))
            writer.commit()
            if due(now, last_check, probe_seconds):
                with connection() as reader:
                    reader.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    reader.execute("SET LOCAL statement_timeout='15s'")
                    sync_probe(writer, reader, database_time(reader), processed)
                writer.execute("UPDATE data_repair_worker SET last_probe_check=%s WHERE id=1", (now,))
                writer.commit()
            for complete, previous, interval in ((False, gap_at, gap_seconds), (True, audit_at, audit_seconds)):
                if not due(now, previous, interval):
                    continue
                with connection() as reader:
                    reader.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    reader.execute("SET LOCAL statement_timeout='240s'")
                    scan(writer, reader, now, complete)
                column = "last_audit" if complete else "last_gap_scan"
                writer.execute(f"UPDATE data_repair_worker SET {column}=clock_timestamp(),heartbeat=clock_timestamp() WHERE id=1")
                writer.commit()
            writer.execute("UPDATE data_repair_worker SET heartbeat=clock_timestamp(),status='idle' WHERE id=1")
        except Exception:
            writer.rollback()
            writer.execute("UPDATE data_repair_worker SET heartbeat=clock_timestamp(),status='error' WHERE id=1")
            writer.commit()
            raise


def interval(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--healthcheck", action="store_true")
    args = parser.parse_args()
    probe = interval("DATA_REPAIR_PROBE_SECONDS", 60)
    gaps = interval("DATA_REPAIR_GAP_SECONDS", 300)
    audit = interval("DATA_REPAIR_AUDIT_SECONDS", 86400)
    if os.getenv("DATA_REPAIR_DRY_RUN", "1") != "1":
        parser.error("V1 supports dry-run mode only")
    if args.healthcheck:
        with connection() as conn:
            row = conn.execute("SELECT heartbeat,status FROM data_repair_worker WHERE id=1").fetchone()
            if not row or row[1] == "error" or due(database_time(conn), row[0], max(probe * 3, 300)):
                raise SystemExit(1)
        return
    logging.basicConfig(level=logging.INFO)
    LOG.info("Starting dry-run worker for %s on %s", SYMBOL, BROKER)
    while True:
        started = time.monotonic()
        try:
            run_once(probe, gaps, audit)
        except Exception:
            LOG.exception("Data repair cycle failed")
            if args.once:
                raise
        if args.once:
            return
        time.sleep(max(0, min(probe, gaps, audit) - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
