"""Read-only views over worker evidence and audit snapshots."""
from psycopg import sql
from psycopg.rows import dict_row
from rest_framework.decorators import api_view
from rest_framework.response import Response

from assistant.data_repair.offset_registry import BROKER, SYMBOL, status as offset_status
from assistant.data_repair.worker import interval
from assistant.timescale_store import connection
from .recovery import snapshot as recovery_snapshot

VERDICTS = {
    "pending": ("pending_missing", "verified_h4_candidate"),
    "conflicts": ("conflicting_ohlc", "conflicting_probe_prices", "partial_m1_mismatch"),
    "matches": ("historical_match", "verified_corrected_reference", "partial_m1_match", "verified_h4_candidate"),
    "rejected": ("unverified_reference", "unverified_offset", "partial_m1_match", "partial_m1_mismatch",
                 "insufficient_m1", "misaligned_timestamp", "invalid_ohlc", "not_closed",
                 "conflicting_ohlc", "conflicting_probe_prices"),
}


def read_only(conn):
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    conn.row_factory = dict_row


def exists(conn, table):
    return conn.execute("SELECT to_regclass(%s) IS NOT NULL AS present", (table,)).fetchone()["present"]


def worker_status(conn):
    if not exists(conn, "data_repair_worker"):
        return {"status": "not_started", "dry_run": True}
    ttl = max(300, interval("DATA_REPAIR_PROBE_SECONDS", 60) * 3)
    row = conn.execute(
        """SELECT heartbeat,status,probe_status,probe_received_at,last_sync,last_gap_scan,last_audit,
                  to_jsonb(w)->>'archive_status' AS archive_status,
                  to_jsonb(w)->>'engine_version' AS engine_version,
                  clock_timestamp()-heartbeat > make_interval(secs => %s) AS heartbeat_stale
           FROM data_repair_worker AS w WHERE id=1""", (ttl,),
    ).fetchone()
    return {**(row or {"status": "not_started"}), "dry_run": True}


@api_view(["GET"])
def worker(request):
    with connection() as conn:
        read_only(conn)
        return Response(worker_status(conn))


@api_view(["GET"])
def summary(request):
    with connection() as conn:
        read_only(conn)
        status = worker_status(conn)
        result = {"symbol": SYMBOL, "broker": BROKER, "worker": status, "total_stored": None,
                  "timeframes": {}, "recent": {}, "evidence": {}, "dst": offset_status(),
                  "recovery": recovery_snapshot(conn)}
        if exists(conn, "data_repair_audits"):
            for scope, key in (("historical", "timeframes"), ("recent", "recent")):
                audit = conn.execute(
                    "SELECT summary FROM data_repair_audits WHERE scope=%s ORDER BY id DESC LIMIT 1", (scope,),
                ).fetchone()
                if audit:
                    result[key] = audit["summary"]
            if result["timeframes"]:
                result["total_stored"] = sum(row["stored"] for row in result["timeframes"].values())
        if exists(conn, "data_repair_evidence"):
            for row in conn.execute(
                "SELECT timeframe,verdict,count(*) AS count FROM data_repair_evidence WHERE current GROUP BY timeframe,verdict"
            ):
                result["evidence"].setdefault(row["timeframe"], {})[row["verdict"]] = row["count"]
        return Response(result)


def history(request, table, columns, filters=None):
    mode = request.query_params.get("kind", "all")
    try:
        limit = int(request.query_params.get("limit", 25))
        before = int(request.query_params.get("before", 2**63 - 1))
        if not (1 <= limit <= 100 and 1 <= before < 2**63):
            raise ValueError
        if mode != "all" and (filters is None or mode not in filters):
            raise ValueError
    except ValueError:
        return Response({"detail": "Invalid limit, before cursor or kind"}, status=400)

    with connection() as conn:
        read_only(conn)
        if not exists(conn, table):
            return Response({"items": [], "next_before": None})
        query = sql.SQL("SELECT {} FROM {} AS history_row WHERE id < %s").format(
            sql.SQL(", ").join(
                sql.SQL("to_jsonb(history_row)->'details' AS details") if column == "gap_details"
                else sql.Identifier(column) for column in columns
            ), sql.Identifier(table),
        )
        params = [before]
        if mode != "all":
            query += sql.SQL(" AND current AND verdict = ANY(%s)")
            params.append(list(filters[mode]))
        rows = conn.execute(query + sql.SQL(" ORDER BY id DESC LIMIT %s"), (*params, limit + 1)).fetchall()
        return Response({"items": rows[:limit], "next_before": rows[limit - 1]["id"] if len(rows) > limit else None})


@api_view(["GET"])
def gaps(request):
    return history(request, "data_repair_gaps",
                   ("id", "timeframe", "start_time", "end_time", "missing", "classification", "first_seen", "last_seen", "gap_details"))


@api_view(["GET"])
def repairs(request):
    return history(request, "data_repair_evidence",
                   ("id", "timeframe", "server_time", "utc_time", "verdict", "current", "details", "first_seen", "last_seen"),
                   VERDICTS)
