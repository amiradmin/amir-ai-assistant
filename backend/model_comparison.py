"""Read-only V19 pinned pair comparison."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.model_comparison import summarize,MIN_N,MIN_DAYS

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V19 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("model_comparison_monitor","model_comparison_pair","model_comparison_v1")):
            return Response(dict(status="WAITING_FOR_WORKER",horizons=[]))
        monitor=conn.execute("SELECT checked_at,payload FROM model_comparison_monitor WHERE id=1").fetchone()
        pair=conn.execute("SELECT champion,challenger,registered_at FROM model_comparison_pair WHERE version='v19-r1' ORDER BY registered_at DESC LIMIT 1").fetchone()
        rows=conn.execute("""SELECT origin,horizon,target,reference,predictions,actual FROM model_comparison_v1
            WHERE version='v19-r1' AND champion=%s AND challenger=%s ORDER BY origin DESC,horizon LIMIT 10000""",(pair[0],pair[1])).fetchall() if pair else []
    return Response(dict(status="RESEARCH_ONLY",version="v19-r1",timeframe="M15",
        monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        pair=dict(champion=pair[0],challenger=pair[1],registered_at=pair[2].isoformat()) if pair else None,
        recorded_origins=len({r[0] for r in rows}),pending=sum(r[5] is None for r in rows),
        gates=dict(min_nonoverlap=MIN_N,min_dates=MIN_DAYS,mae_improvement_fraction=.01,positive_day_fraction=.6),
        horizons=summarize(rows),promotion_enabled=False,
        note="One pinned candidate pair, latest 2000 origins. Review gates are descriptive, per horizon and model; no automatic promotion. Directional net proxy assumes reference-close entry and 2 bps costs; not an executable strategy or actual trade return. Later candidates remain queued in V18 registry."))
