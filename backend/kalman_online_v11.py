"""V11 read-only matched forward decision diagnostics."""
import numpy as np
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.kalman_directional import score
from assistant.kalman_walkforward_v2 import nonoverlap,interval
from assistant.kalman_online_v10 import COST,MIN_COMPLETED

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V11 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(table,)).fetchone()[0] for table in
            ("kalman_online_v11_forecast","kalman_online_v11_monitor","kalman_rl_forward_v1")):
            return Response({"status":"WAITING_FOR_WORKER","timeframe":"M15","cohorts":{}})
        monitor=conn.execute("SELECT checked_at,payload FROM kalman_online_v11_monitor WHERE id=1").fetchone()
        keyrow=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
        key=keyrow[0] if keyrow else None
        result={}
        for cohort in ("CORE","RIDGE_MATCHED"):
            rows=conn.execute("""SELECT v.origin,v.horizon,v.target,v.issued_at,v.reference,v.decision,v.comparators,f.actual
                FROM kalman_online_v11_forecast v JOIN kalman_rl_forward_v1 f
                ON f.origin=v.origin AND f.horizon=v.horizon AND f.artifact_id=v.artifact_id
                AND f.target=v.target AND f.reference=v.reference
                WHERE v.artifact_id=%s AND v.cohort=%s
                ORDER BY v.origin DESC,v.horizon LIMIT 10000""",(key,cohort)).fetchall() if key else []
            horizons=[]
            for h in range(1,6):
                subset=[v for v in rows if v[1]==h]
                completed=sorted([v for v in subset if v[7] is not None and v[7]>0],key=lambda v:v[0])
                post=[v for v in completed if min(v[5]["n9"],v[5]["n10"])>=MIN_COMPLETED]
                def metrics(data):
                    if not data:return {}
                    origins=np.array([int(v[0].timestamp()) for v in data])
                    returns=np.array([10000*(v[7]/v[4]-1) for v in data])
                    result={}
                    for name in ("V11_COMBINED","V10_DIRECTIONAL","V9_DIRECTION","EQUAL_VOTE","WAIT"):
                        actions=np.array([v[5]["action"] if name=="V11_COMBINED" else v[6][name] for v in data],dtype=int)
                        selected=nonoverlap(origins,actions,h,900)
                        net=selected*returns-COST*(selected!=0)
                        result[name]={"all_origins":score(actions,returns,COST),
                            "nonoverlap":score(selected,returns,COST),
                            "net_interval":interval(net,origins,900)}
                    return result
                newest=subset[0] if subset else None
                latest=None if newest is None else dict(origin=newest[0].isoformat(),target=newest[2].isoformat(),
                    issued_at=newest[3].isoformat(),reference=newest[4],decision=newest[5],
                    comparators=newest[6],actual=newest[7])
                horizons.append(dict(horizon=h,completed=len(completed),metrics=metrics(completed),
                    post_warmup_metrics=metrics(post),latest=latest))
            result[cohort]=dict(recorded_origins=len({v[0] for v in rows}),
                pending_horizons=sum(v[7] is None for v in rows),horizons=horizons)
    return Response(dict(status="RESEARCH_ONLY",timeframe="M15",artifact_id=key,cohorts=result,
        monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        note="Matched V9/V10 decisions recorded before target close. All metrics are hypothetical close-to-close research with assumed 2 bps costs. Move-to-volatility is a heuristic, not stop-loss risk/reward or a probability. No entry/exit execution, automatic trading or live promotion."))
