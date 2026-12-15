"""V15.2 read-only prospective performance ledger."""
from collections import defaultdict
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.strategy_forward import VERSION,STRATEGIES

def stats(rows,cost):
    values=[r[4]["gross_bps"]-cost for r in rows if r[4] and "gross_bps" in r[4]]
    total=peak=dd=0.
    for v in values:
        total+=v;peak=max(peak,total);dd=max(dd,peak-total)
    n=len(values);gain=sum(v for v in values if v>0);loss=-sum(v for v in values if v<0)
    return dict(n=n,win_rate=sum(v>0 for v in values)/n if n else None,
        expectancy_bps=total/n if n else None,net_bps=total if n else None,
        profit_factor=gain/loss if loss else None,drawdown_bps=dd if n else None)

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V15.2 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("strategy_forward_v1","strategy_forward_monitor")):
            return Response(dict(status="WAITING_FOR_WORKER",strategies={}))
        monitor=conn.execute("SELECT checked_at,payload FROM strategy_forward_monitor WHERE id=1").fetchone()
        rows=conn.execute("""SELECT origin,strategy,pattern,selected,outcome,issued_at,entry_at,target_at
            FROM strategy_forward_v1 WHERE version=%s ORDER BY origin DESC,strategy LIMIT 12000""",(VERSION,)).fetchall()[::-1]
    result={}
    for key in STRATEGIES:
        group=[r for r in rows if r[1]==key]
        selected=[r for r in group if r[3]]
        regimes=defaultdict(list)
        for r in selected:regimes[r[2]["regime"]].append(r)
        result[key]=dict(scans=len(group),matches=sum(r[2]["status"]=="PATTERN_MATCH" for r in group),
            selected=len(selected),pending=sum(r[4] is None for r in selected),
            unresolved=sum(r[4] is not None and "gross_bps" not in r[4] for r in selected),
            costs={str(c):stats(selected,c) for c in (2,5,10)},
            regimes={k:stats(v,2) for k,v in sorted(regimes.items())})
    recent=[dict(origin=r[0].isoformat(),strategy=r[1],pattern=r[2],selected=r[3],outcome=r[4],
        issued_at=r[5].isoformat(),entry_at=r[6].isoformat(),target_at=r[7].isoformat()) for r in rows[-36:][::-1]]
    return Response(dict(status="RESEARCH_ONLY",version=VERSION,timeframe="M15",strategies=result,
        monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,recent=recent,
        note="Prospective only; no backfill. Latest 2000 scanned origins per strategy. Independent nonoverlapping windows, one latency candle and five holding candles. Cost stress 2/5/10 bps. Additive equal-notional returns, not account equity. No policy changes or orders."))
