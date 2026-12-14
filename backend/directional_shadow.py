"""Read-only directional shadow dashboard."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.directional_shadow import NAMES,COST,MARGIN
from assistant.kalman_directional import score
from assistant.kalman_directional_v2 import labels,brier
from assistant.kalman_walkforward_v2 import nonoverlap
import numpy as np

@api_view(["GET"])
def performance(request):
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('directional_shadow_monitor')").fetchone()[0]:
            return Response({"status":"WORKER_NOT_INITIALIZED","mode":"SHADOW_ONLY","stats":[]})
        monitor=conn.execute("SELECT checked_at,payload FROM directional_shadow_monitor WHERE id=1").fetchone()
        version=conn.execute("SELECT id,created_at,target_end,metadata FROM directional_shadow_versions ORDER BY created_at DESC LIMIT 1").fetchone()
        latest=conn.execute("""SELECT model,origin,target,issued_at,version_id,reference,probabilities,action,expected_bps,actual
            FROM directional_shadow_forecasts WHERE origin=(SELECT max(origin) FROM directional_shadow_forecasts) ORDER BY model""").fetchall()
        stats=[]
        for name in NAMES:
            rows=conn.execute("""SELECT extract(epoch from origin)::bigint,reference,actual,probabilities,action,version_id
              FROM directional_shadow_forecasts WHERE model=%s AND actual IS NOT NULL ORDER BY origin""",(name,)).fetchall()
            counts=conn.execute("SELECT count(*),count(*) FILTER(WHERE actual IS NULL) FROM directional_shadow_forecasts WHERE model=%s",(name,)).fetchone()
            def metrics(rows):
                if not rows:return None
                o=np.array([r[0] for r in rows]); ret=10000*(np.array([r[2]/r[1] for r in rows])-1)
                p=np.array([r[3] for r in rows]); a=np.array([r[4] for r in rows])
                losses=brier(p,labels(ret,COST+MARGIN))
                recent=float(losses[-50:].mean()) if len(rows)>=100 else None
                prior=float(losses[-100:-50].mean()) if len(rows)>=100 else None
                return {"n":len(rows),"brier":float(losses.mean()),"policy":score(nonoverlap(o,a,5,900),ret,COST),
                        "recent_brier":recent,"previous_brier":prior,"deterioration":None if prior is None else recent-prior}
            stats.append({"model":name,"issued":counts[0],"pending":counts[1],"all":metrics(rows),
                          "current":metrics([r for r in rows if version and r[5]==version[0]])})
    return Response({"mode":"SHADOW_ONLY","status":monitor[1]["status"] if monitor else "STARTING",
         "monitor":dict(monitor[1],checked_at=monitor[0]) if monitor else None,
         "version":dict(zip(("id","created_at","target_end","metadata"),version)) if version else None,
         "stats":stats,"latest":[dict(zip(("model","origin","target","issued_at","version_id","reference","probabilities","action","expected_bps","actual"),r)) for r in latest]})
