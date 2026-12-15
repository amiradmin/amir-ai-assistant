"""V10 read-only forward directional diagnostics."""
import numpy as np
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.kalman_online_v10 import NAMES,RIDGE_NAMES,COST,MARGIN,MIN_COMPLETED,MIN_REGIME,MIN_VOTE,weights
from assistant.kalman_directional import score
from assistant.kalman_walkforward_v2 import nonoverlap,interval

def metrics(rows,names,h):
    if not rows:return {}
    origins=np.array([int(v[0].timestamp()) for v in rows])
    returns=np.array([10000*(v[9]/v[4]-1) for v in rows])
    result={}
    for k in (*names,"V10_DIRECTIONAL","EQUAL_VOTE","WAIT"):
        actions=np.array([v[6][k] for v in rows],dtype=int)
        selected=nonoverlap(origins,actions,h,900)
        def subgroup(sign):
            mask=actions==sign
            return {"n":int(mask.sum()),"accuracy":float((actions[mask]*returns[mask]>0).mean()) if mask.any() else None}
        net=selected*returns-COST*(selected!=0)
        result[k]={"all_origins":score(actions,returns,COST),
                   "nonoverlap":score(selected,returns,COST),
                   "buy":subgroup(1),"sell":subgroup(-1),
                   "net_interval":interval(net,origins,900)}
    return result

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V10 supports M15 only"},status=422)
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('kalman_online_v10_forecast')").fetchone()[0]:
            return Response({"status":"WAITING_FOR_WORKER","timeframe":"M15","cohorts":{}})
        monitor=conn.execute("SELECT checked_at,payload FROM kalman_online_v10_monitor WHERE id=1").fetchone()
        keyrow=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
        key=keyrow[0] if keyrow else None
        result={}
        for cohort,names in (("CORE",NAMES),("RIDGE_MATCHED",RIDGE_NAMES)):
            rows=conn.execute("""SELECT v.origin,v.horizon,v.target,v.issued_at,v.reference,v.regime,
                v.actions,v.weights,v.learned_n,f.actual,v.policy_scope,v.scores
                FROM kalman_online_v10_forecast v JOIN kalman_rl_forward_v1 f
                ON f.origin=v.origin AND f.horizon=v.horizon AND f.artifact_id=v.artifact_id
                WHERE v.artifact_id=%s AND v.cohort=%s
                ORDER BY v.origin DESC,v.horizon LIMIT 10000""",(key,cohort)).fetchall() if key else []
            saved=conn.execute("""SELECT horizon,regime,payload FROM kalman_online_v10_state
                WHERE artifact_id=%s AND cohort=%s""",(key,cohort)).fetchall() if key else []
            horizons=[]
            for h in range(1,6):
                subset=[v for v in rows if v[1]==h]
                completed=sorted([v for v in subset if v[9] is not None and v[9]>0],key=lambda v:v[0])
                post=[v for v in completed if v[8]>=MIN_COMPLETED]
                scopes={}
                for hh,regime,s in saved:
                    if hh!=h:continue
                    scopes[regime]={"n":s["n"],"weights":{side:weights(s,names,side) for side in ("buy","sell")},
                        "experts":s["experts"]}
                newest=subset[0] if subset else None
                latest=None if newest is None else {"origin":newest[0].isoformat(),"target":newest[2].isoformat(),
                    "issued_at":newest[3].isoformat(),"regime":newest[5],"actions":newest[6],
                    "weights":newest[7],"learned_n":newest[8],"actual":newest[9],"scope":newest[10],"scores":newest[11]}
                horizons.append({"horizon":h,"learned_n":scopes.get("GLOBAL",{}).get("n",0),
                    "scopes":scopes,"metrics":metrics(completed,names,h),"post_warmup_metrics":metrics(post,names,h),
                    "latest":latest})
            result[cohort]={"recorded_origins":len({v[0] for v in rows}),
                "pending_horizons":sum(v[9] is None for v in rows),"horizons":horizons}
    return Response({"status":"RESEARCH_ONLY","timeframe":"M15","artifact_id":key,
        "monitor":dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        "minimum_completed":MIN_COMPLETED,"minimum_regime":MIN_REGIME,"minimum_vote":MIN_VOTE,
        "cost_bps":COST,"margin_bps":MARGIN,"cohorts":result,
        "note":"V10 learns only from its own previously issued cohorts. Directional weights use discounted hit and cost-adjusted rewards, not calibrated probabilities. WAIT during global warmup; regime weights require 50 completed observations. Last price is excluded from directional experts because it never votes. Nonoverlapping close-to-close results use assumed costs, not executable fills. Latest source artifact only; no automatic trading or promotion."})
