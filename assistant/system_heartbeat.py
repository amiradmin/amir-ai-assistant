"""Lifecycle heartbeat for the existing data-repair worker."""
from datetime import timedelta
import logging
from pathlib import Path
from uuid import uuid4

from psycopg.rows import dict_row

from assistant.timescale_store import connection

LOG = logging.getLogger(__name__)
INTERVAL = 10
LOCK = 817340261947
SCHEMA = """
CREATE TABLE IF NOT EXISTS recovery_system_runs (
    run_id uuid PRIMARY KEY, boot_id text, started_at timestamptz NOT NULL,
    last_heartbeat timestamptz NOT NULL, clean_shutdown_at timestamptz,
    previous_end timestamptz, downtime_seconds bigint, interruption text
);
CREATE INDEX IF NOT EXISTS recovery_system_runs_started ON recovery_system_runs(started_at DESC);
"""


def boot_id():
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return None


def interruption(previous, started, current_boot):
    if not previous:
        return None, None, None
    clean = previous["clean_shutdown_at"]
    end = clean or previous["last_heartbeat"]
    old_boot = previous["boot_id"]
    if current_boot and old_boot and current_boot != old_boot:
        kind = "host_shutdown" if clean else "host_unclean_restart"
    elif current_boot and old_boot:
        kind = "service_restart" if clean else "service_or_docker_interruption"
    else:
        kind = "restart_cause_unknown"
    return end, max(0, (started - end) // timedelta(seconds=1)), kind


def pulse(conn, run, current_boot):
    conn.row_factory = dict_row
    updated = conn.execute(
        """UPDATE recovery_system_runs SET last_heartbeat=clock_timestamp()
           WHERE run_id=%s""", (run,),
    )
    if updated.rowcount:
        return
    now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    prev = conn.execute("SELECT * FROM recovery_system_runs ORDER BY started_at DESC LIMIT 1").fetchone()
    end, seconds, kind = interruption(prev, now, current_boot)
    conn.execute(
        "INSERT INTO recovery_system_runs VALUES(%s,%s,%s,%s,NULL,%s,%s,%s)",
        (run, current_boot, now, now, end, seconds, kind),
    )


def mark_clean(conn, run):
    conn.execute("UPDATE recovery_system_runs SET clean_shutdown_at=clock_timestamp() WHERE run_id=%s", (run,))


def run(stop):
    run_id = uuid4()
    current_boot = boot_id()
    while not stop.is_set():
        try:
            with connection() as conn:
                if not conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]:
                    stop.wait(INTERVAL)
                    continue
                conn.execute(SCHEMA)
                conn.commit()
                while not stop.is_set():
                    pulse(conn, run_id, current_boot)
                    conn.commit()
                    stop.wait(INTERVAL)
                mark_clean(conn, run_id)
        except Exception:
            LOG.exception("System heartbeat storage is unavailable")
            stop.wait(INTERVAL)


def snapshot(conn, now):
    if not conn.execute("SELECT to_regclass('recovery_system_runs') AS name").fetchone()["name"]:
        return {"heartbeat": None, "recent_downtime": []}
    runs = list(conn.execute(
        """SELECT boot_id,started_at,last_heartbeat,clean_shutdown_at,previous_end,downtime_seconds,interruption
           FROM recovery_system_runs ORDER BY started_at DESC LIMIT 6"""
    ))
    current = runs[0] if runs else None
    if current:
        current = {**current, "stale": current["clean_shutdown_at"] is not None
                   or now - current["last_heartbeat"] > timedelta(seconds=30)}
    return {"heartbeat": current, "recent_downtime": [r for r in runs if r["interruption"]]}
