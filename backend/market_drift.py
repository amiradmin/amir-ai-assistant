"""V20 read-only drift status and persistent transitions."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection

@api_view(["GET"])
def status(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V20 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("market_drift_monitor","market_drift_event")):
            return Response(dict(status="WAITING_FOR_WORKER",monitor=None,events=[]))
        monitor=conn.execute("SELECT checked_at,payload FROM market_drift_monitor WHERE id=1").fetchone()
        events=conn.execute("""SELECT id,created_at,scope,status,payload FROM market_drift_event
            WHERE version='v20-r1' ORDER BY id DESC LIMIT 100""").fetchall()
    return Response(dict(status="RESEARCH_ONLY",version="v20-r1",
        monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        events=[dict(id=r[0],created_at=r[1].isoformat(),scope=r[2],status=r[3],details=r[4]) for r in events],
        note="Monitoring only. Recent and preceding observation windows are disjoint, not fixed calendar periods. Thresholds are descriptive and unvalidated. Stale data may reflect a closed market. V20 itself does not trigger retraining. V22 independently checks eligible persistent DQN error drift in the scheduler. No automatic promotion or trading changes."))
