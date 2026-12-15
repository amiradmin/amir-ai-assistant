"""V18 read-only candidate registry and scheduler status."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection

@api_view(["GET"])
def status(request):
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("retraining_monitor_v1","retraining_candidate_v1","retraining_attempt_v1")):
            return Response(dict(status="WAITING_FOR_WORKER",candidates=[],attempts=[]))
        monitor=conn.execute("SELECT checked_at,payload FROM retraining_monitor_v1 WHERE id=1").fetchone()
        candidates=conn.execute("""SELECT candidate_id,created_at,recipe,training_cutoff,
            payload-'agents' AS summary FROM retraining_candidate_v1 ORDER BY created_at DESC LIMIT 20""").fetchall()
        attempts=conn.execute("""SELECT id,started_at,finished_at,status,details FROM retraining_attempt_v1
            ORDER BY id DESC LIMIT 20""").fetchall()
    return Response(dict(status="RESEARCH_ONLY",monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        candidates=[dict(candidate_id=r[0],created_at=r[1].isoformat(),recipe=r[2],training_cutoff=r[3].isoformat(),summary=r[4]) for r in candidates],
        attempts=[dict(id=r[0],started_at=r[1].isoformat(),finished_at=r[2].isoformat() if r[2] else None,status=r[3],details=r[4]) for r in attempts],
        note="Isolated frozen RL V4/V5 candidate cohorts only. No changes to active model artifacts, predictions, journal or execution. Chronological retrospective diagnostics are not forward validation."))
