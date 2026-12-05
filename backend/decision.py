from datetime import datetime, timedelta, timezone

from psycopg.rows import tuple_row
from rest_framework.decorators import api_view
from rest_framework.response import Response

from assistant.data_repair.offset_registry import BROKER
from assistant.data_repair.utc_normalizer import MINUTES
from assistant.decision import evaluate
from assistant.recovery import NATIVE_SOURCE, offset_at, utc_end
from assistant.timescale_store import connection, fetch_bars
from .recovery import effective_periods, snapshot
from .recovery_store import DECISION_TFS, analysis_bars


@api_view(["GET"])
def decision(request):
    with connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        recovery = snapshot(conn)
        staged = {}
        if recovery["ready"]:
            approved = effective_periods(conn)
            for tf in DECISION_TFS:
                minutes = MINUTES[tf]
                staged[tf] = [row for row in analysis_bars(conn, tf)
                              if (period := offset_at(approved, row["utc_open"]))
                              and row["utc_open"] + timedelta(minutes=minutes) <= utc_end(period)
                              and row["time"] + period.minutes * 60 == row["server_open"]]
        conn.row_factory = tuple_row
        frames = {}
        for tf in DECISION_TFS:
            canonical = fetch_bars(conn, "XAUUSD_l", tf, 60)
            merged = {bar["time"]: bar for bar in staged.get(tf, [])}
            merged.update({bar["time"]: bar for bar in canonical if bar["source"] == "ea_utc"})
            frames[tf] = [merged[t] for t in sorted(merged)[-60:]]
        rows = conn.execute("SELECT received_at,payload FROM ea_snapshot ORDER BY received_at DESC LIMIT 2").fetchall()
        account = None
        if len(rows) == 1 and rows[0][1].get("server") == BROKER:
            account = dict(rows[0][1], received_at=rows[0][0].timestamp())
        row = conn.execute("SELECT created_at,payload FROM gemini_skill_reports ORDER BY created_at DESC LIMIT 1").fetchone()
    news = None
    if row:
        f = row[1].get("evidence", {}).get("fundamental", {})
        news = {"status": "CONTEXT_ONLY", "score": f.get("score"), "report_at": row[0].isoformat(),
                "headline_at": f.get("created_at"), "analysis": row[1].get("analysis", {}).get("fundamental")}
    result = evaluate(frames if recovery["ready"] else {}, account, datetime.now(timezone.utc).timestamp(), news,
                      bar_sources=("ea_utc", NATIVE_SOURCE))
    result["checks"].insert(0, {"name": "Recovery readiness", "passed": recovery["ready"],
                                "detail": recovery.get("blocking_reason") or recovery["state"].replace("_", " ").lower()})
    result["recovery_state"] = recovery["state"]
    return Response(result)
