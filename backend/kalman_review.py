"""Read-only review of immutable, fully evaluated five-step forecasts."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from .kalman_analysis import INTERVALS

QUERIES = {
    "original": """SELECT origin,horizon,target,reference,actual,predicted,NULL::double precision AS ridge,
                          evaluated_at,NULL::timestamptz AS model_created_at
                   FROM kalman_outlook_v1 WHERE frame=%s AND actual>0 AND evaluated_at IS NOT NULL
                     AND target<=clock_timestamp()""",
    "optimized": """SELECT origin,horizon,target,reference,actual,NULL::double precision AS predicted,predicted AS ridge,
                           evaluated_at,model_created_at
                    FROM kalman_shadow_v1 WHERE frame=%s AND actual>0 AND evaluated_at IS NOT NULL
                      AND target<=clock_timestamp()""",
    "compare": """SELECT o.origin,o.horizon,o.target,o.reference,o.actual,o.predicted,s.predicted AS ridge,
                         greatest(o.evaluated_at,s.evaluated_at) AS evaluated_at,s.model_created_at
                  FROM kalman_outlook_v1 o JOIN kalman_shadow_v1 s
                    ON o.frame=s.frame AND o.origin=s.origin AND o.horizon=s.horizon
                    AND o.target=s.target AND o.reference=s.reference AND o.actual=s.actual
                  WHERE o.frame=%s AND o.actual>0 AND o.evaluated_at IS NOT NULL
                    AND s.evaluated_at IS NOT NULL AND o.target<=clock_timestamp()"""
}

def summarize(rows,step):
    if len(rows)!=5 or [r[1] for r in rows]!=list(range(1,6)):
        return None
    origin,reference=rows[0][0],rows[0][3]
    if any(r[0]!=origin or r[3]!=reference or (r[2]-origin).total_seconds()!=r[1]*step
           or r[8]!=rows[0][8] for r in rows):
        return None
    steps=[dict(zip(("horizon","target","reference","actual","original","ridge"),r[1:7])) for r in rows]
    metrics={}
    for name in ("original","ridge"):
        if all(s[name] is not None for s in steps):
            errors=[abs(s[name]-s["actual"]) for s in steps]
            final=steps[-1]
            sign=lambda p:(p>reference)-(p<reference)
            metrics[name]={"mae":sum(errors)/5,"last_step_error":errors[-1],
                           "direction_hit":sign(final[name])==sign(final["actual"])}
    return {"origin":origin,"completed_at":rows[-1][2],"evaluated_at":max(r[7] for r in rows),
            "model_created_at":rows[0][8],"steps":steps,"metrics":metrics,
            "baseline_mae":sum(abs(s["actual"]-reference) for s in steps)/5}

@api_view(["GET"])
def review(request):
    frame=request.query_params.get("timeframe","M15")
    mode=request.query_params.get("model","original")
    if frame not in INTERVALS or mode not in QUERIES:
        return Response({"detail":"Invalid timeframe or model"},status=422)
    # Query strings are fixed server-side constants; user inputs remain parameters.
    query="""WITH evaluated AS ("""+QUERIES[mode]+"""),
        complete AS (SELECT origin FROM evaluated GROUP BY origin
                     HAVING count(*)=5 AND count(DISTINCT horizon)=5
                     ORDER BY origin DESC LIMIT 10)
        SELECT e.* FROM evaluated e JOIN complete c USING(origin)
        ORDER BY e.origin DESC,e.horizon"""
    with connection() as conn:
        rows=conn.execute(query,(frame,)).fetchall()
    from itertools import groupby
    windows=[summarize(list(group),INTERVALS[frame]) for _,group in groupby(rows,key=lambda r:r[0])]
    return Response({"timeframe":frame,"model":mode,"source":"server_recorded_completed_only",
                     "windows":[w for w in windows if w is not None]})
