"""Read-only matched forward leaderboard; no historical backfill."""
from collections import defaultdict
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.kalman_rl_forward import MODELS
from assistant.kalman_walkforward_v2 import interval
import numpy as np

def stats(rows,name):
    pairs=[(p[name],a,r) for p,a,r in rows if name in p]
    n=len(pairs)
    if not n:return {"n":0,"mae":None,"mae_bps":None,"direction_accuracy":None,"active_accuracy":None,"coverage":None}
    p,a,r=np.asarray(pairs).T
    active=np.sign(p-r)!=0
    hit=np.sign(p-r)==np.sign(a-r)
    return {"n":n,"mae":float(np.mean(abs(p-a))),"mae_bps":float(np.mean(10000*abs(p-a)/r)),
            "direction_accuracy":float(hit.mean()),"active_accuracy":float(hit[active].mean()) if active.any() else None,
            "coverage":float(active.mean())}

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"Forward RL V1 supports M15 only"},status=422)
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('kalman_rl_forward_v1')").fetchone()[0]:
            return Response({"status":"WAITING_FOR_WORKER","timeframe":"M15","stats":[]})
        monitor=conn.execute("SELECT checked_at,payload FROM kalman_rl_forward_monitor WHERE id=1").fetchone()
        latest=conn.execute("""SELECT artifact_id,created_at,payload FROM kalman_rl_artifact_v1
          ORDER BY created_at DESC,artifact_id DESC LIMIT 1""").fetchone()
        version=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
        key=version[0] if version else None
        rows=conn.execute("""SELECT origin,horizon,target,issued_at,reference,predictions,actions,actual,artifact_id
          FROM kalman_rl_forward_v1 WHERE artifact_id=%s ORDER BY origin DESC,horizon LIMIT 10000""",(key,)).fetchall() if key else []
    groups=defaultdict(list)
    for o,h,t,i,r,p,actions,a,k in rows:
        if a is not None and a>0:groups[h].append((p,a,r))
    output=[]
    for h in range(1,6):
        group=groups[h]
        common=[v for v in group if all(m in v[0] for m in MODELS)]
        ridge=[v for v in common if "RIDGE_RECORDED" in v[0]]
        output.append({"horizon":h,"models":{m:stats(common,m) for m in MODELS},
          "ridge_matched":{m:stats(ridge,m) for m in (*MODELS,"RIDGE_RECORDED")}})
    newest=rows[0][0] if rows else None
    recent=[{"origin":o.isoformat(),"horizon":h,"target":t.isoformat(),"issued_at":i.isoformat(),
       "reference":r,"predictions":p,"actions":actions,"actual":a,"artifact_id":k} for o,h,t,i,r,p,actions,a,k in rows if o==newest]
    return Response({"status":"RESEARCH_ONLY","timeframe":"M15","artifact_id":key,
        "latest_artifact":None if not latest else {"id":latest[0],"created_at":latest[1].isoformat(),"samples":latest[2]["samples"],"diagnostic_mae_bps":latest[2]["diagnostic_mae_bps"]},
        "monitor":None if not monitor else dict(monitor[1],checked_at=monitor[0].isoformat()),
        "recorded_origins":len({v[0] for v in rows}),"pending_horizons":sum(v[7] is None for v in rows),
        "stats":output,"latest":recent,
        "note":"Latest recorded artifact only, up to 2,000 origins. Matched price errors; Ridge subset uses only forecasts already recorded at RL issuance. Flat predictions are excluded from active directional accuracy. No trade signals or automatic promotion. Frozen rolling replay is not online learning."})
