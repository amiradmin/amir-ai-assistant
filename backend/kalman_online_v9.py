"""V9 matched forward evaluation and online state diagnostics."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.kalman_online_v9 import CORE,RIDGE,weights,MIN_COMPLETED,DECAY
from backend.kalman_rl_forward import stats
from assistant.kalman_walkforward_v2 import interval
import numpy as np

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V9 supports M15 only"},status=422)
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('kalman_online_v9_forecast')").fetchone()[0]:
            return Response({"status":"WAITING_FOR_WORKER","timeframe":"M15","cohorts":{}})
        monitor=conn.execute("SELECT checked_at,payload FROM kalman_online_v9_monitor WHERE id=1").fetchone()
        keyrow=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
        key=keyrow[0] if keyrow else None
        result={}
        for cohort,names in (("CORE",CORE),("RIDGE_MATCHED",RIDGE)):
            rows=conn.execute("""SELECT v.origin,v.horizon,v.target,v.issued_at,v.reference,v.predictions,
                v.weights,v.learned_n,f.actual
                FROM kalman_online_v9_forecast v JOIN kalman_rl_forward_v1 f
                ON f.origin=v.origin AND f.horizon=v.horizon AND f.artifact_id=v.artifact_id
                WHERE v.artifact_id=%s AND v.cohort=%s
                ORDER BY v.origin DESC,v.horizon LIMIT 10000""",(key,cohort)).fetchall() if key else []
            saved=dict(conn.execute("""SELECT horizon,payload FROM kalman_online_v9_state
                WHERE artifact_id=%s AND cohort=%s""",(key,cohort)).fetchall()) if key else {}
            horizons=[]
            for h in range(1,6):
                completed=[v for v in rows if v[1]==h and v[8] is not None and v[8]>0]
                matched=[(v[5],v[8],v[4]) for v in completed]
                metrics={k:stats(matched,k) for k in (*names,"V9_ADAPTIVE","EQUAL_WEIGHT")}
                adaptive=[(v[5],v[8],v[4]) for v in completed if v[7]>=MIN_COMPLETED]
                learned_metrics={k:stats(adaptive,k) for k in metrics}
                s=saved.get(h)
                diagnostics={k:{"recent_mae_bps":s["recent"][k]/s["mass"],
                    "long_term_mae_bps":s["loss"][k]/s["n"]} for k in names} if s and s["n"] else {}
                newest=[v for v in rows if v[1]==h][:1]
                latest=None if not newest else {"origin":newest[0][0].isoformat(),"target":newest[0][2].isoformat(),
                    "issued_at":newest[0][3].isoformat(),"reference":newest[0][4],"predictions":newest[0][5],
                    "weights":newest[0][6],"learned_n":newest[0][7],"actual":newest[0][8]}
                comparisons={}
                active=[v for v in completed if v[7]>=MIN_COMPLETED]
                if active:
                    origins=np.array([int(v[0].timestamp()) for v in active])
                    for k in (*names,"EQUAL_WEIGHT"):
                        delta=np.array([10000*(abs(v[5]["V9_ADAPTIVE"]-v[8])-abs(v[5][k]-v[8]))/v[4] for v in active])
                        comparisons[k]={"mean_delta_bps":float(delta.mean()),"interval":interval(delta,origins,900)}
                horizons.append({"horizon":h,"learned_n":s["n"] if s else 0,
                    "next_weights":weights(s,names) if s else {k:1/len(names) for k in names},
                    "diagnostics":diagnostics,"metrics":metrics,"post_warmup_metrics":learned_metrics,
                    "comparisons":comparisons,"latest":latest})
            result[cohort]={"recorded_origins":len({v[0] for v in rows}),
                "pending_horizons":sum(v[8] is None for v in rows),"horizons":horizons}
    return Response({"status":"RESEARCH_ONLY","timeframe":"M15","artifact_id":key,
        "monitor":dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        "minimum_completed":MIN_COMPLETED,"decay":DECAY,"cohorts":result,
        "note":"Weights learn from completed recorded source forecasts only; separate states per artifact, horizon and expert cohort. The Ridge cohort contains only origins with all six experts. Equal weights until 30 completed source observations. Post-warmup metrics exclude ensembles issued before that threshold. Latest artifact, up to 2000 ensemble origins; learning statistics use all consumed source outcomes. Overlapping forecast errors and exploratory block intervals are not independent trading evidence."})
