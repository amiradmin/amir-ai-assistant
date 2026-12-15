"""V16 prospective policy results; joins only the selected source's outcome."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.strategy_adaptive import VERSION,MIN_GLOBAL,MIN_REGIME,MIN_DAYS,STRESS_COST
from assistant.strategy_forward import VERSION as SOURCE_VERSION

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V16 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("strategy_adaptive_v1","strategy_adaptive_monitor","strategy_forward_v1")):
            return Response(dict(status="WAITING_FOR_WORKER",version=VERSION))
        monitor=conn.execute("SELECT checked_at,payload FROM strategy_adaptive_monitor WHERE id=1").fetchone()
        rows=conn.execute("""SELECT a.origin,a.issued_at,a.entry_at,a.target_at,a.decision,f.outcome
            FROM strategy_adaptive_v1 a LEFT JOIN strategy_forward_v1 f
            ON f.version=a.source_version AND f.origin=a.origin AND f.strategy=a.decision->>'strategy' AND f.selected
            WHERE a.version=%s AND a.source_version=%s ORDER BY a.origin DESC LIMIT 2000""",(VERSION,SOURCE_VERSION)).fetchall()
    active=[r for r in rows if r[4]["strategy"] is not None]
    values=[r[5]["gross_bps"]-2 for r in reversed(active) if r[5] and "gross_bps" in r[5]]
    n=len(values);total=sum(values)
    def item(r):
        return dict(origin=r[0].isoformat(),issued_at=r[1].isoformat(),entry_at=r[2].isoformat(),target_at=r[3].isoformat(),decision=r[4],outcome=r[5])
    return Response(dict(status="RESEARCH_ONLY",version=VERSION,source_version=SOURCE_VERSION,
        gates=dict(global_n=MIN_GLOBAL,regime_n=MIN_REGIME,min_days=MIN_DAYS,stress_cost=STRESS_COST),
        monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        latest=item(rows[0]) if rows else None,recent=[item(r) for r in rows[:20]],
        metrics=dict(origins=len(rows),selected=len(active),wait=len(rows)-len(active),completed=n,
            pending=sum(r[5] is None for r in active),unresolved=sum(r[5] is not None and "gross_bps" not in r[5] for r in active),
            win_rate=sum(v>0 for v in values)/n if n else None,expectancy_bps=total/n if n else None,net_bps=total if n else None),
        note="Latest 2000 prospective V16 decisions. Recomputed evidence uses only matured V15.2 outcomes before issuance. Selection reserves a portfolio-wide window. Fixed heuristic gates and ranking, not probability or validated trading edge. No orders or V11/V12 changes."))
