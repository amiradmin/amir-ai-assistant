"""Read-only V26 minute-origin forecasts and matched outcome diagnostics."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.rolling_forecast import VERSION,FRAMES,MODELS
from backend.kalman_rl_forward import stats
from assistant.rolling_ensemble import KEY,MIN_SAMPLES
from assistant.rolling_ridge import KEY as RIDGE_KEY
ALL_MODELS=(*MODELS,KEY,RIDGE_KEY)

@api_view(["GET"])
def performance(request):
    frame=request.query_params.get("timeframe","M5")
    cadence=request.query_params.get("cadence","1")
    if cadence not in ("1","5"):return Response({"detail":"cadence must be 1 or 5"},status=422)
    if frame not in FRAMES:return Response({"detail":"M5 and M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("rolling_forecast_v1","rolling_forecast_monitor")):
            return Response(dict(status="WAITING_FOR_WORKER",timeframe=frame,latest=[],stats=[]))
        ridge=None
        if conn.execute("SELECT to_regclass('rolling_ridge_monitor')").fetchone()[0]:
            rr=conn.execute("SELECT checked_at,payload FROM rolling_ridge_monitor WHERE id=1").fetchone()
            if rr:ridge=dict(rr[1],checked_at=rr[0])
        if ridge and ridge.get("artifact_id") and conn.execute("SELECT to_regclass('rolling_ridge_artifact')").fetchone()[0]:
            a=conn.execute("SELECT created_at,payload FROM rolling_ridge_artifact WHERE artifact_id=%s",(ridge["artifact_id"],)).fetchone()
            if a:ridge.update(created_at=a[0],data_end=a[1]["data_end"],diagnostics={k:v["diagnostic"] for k,v in a[1]["groups"].items() if k.startswith(frame+"/")})
        m=conn.execute("SELECT checked_at,payload FROM rolling_forecast_monitor WHERE id=1").fetchone()
        learning_exists=conn.execute("SELECT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_name='rolling_forecast_v1' AND column_name='learning')").fetchone()[0]
        extra="learning" if learning_exists else "NULL::jsonb"
        rows=conn.execute("""SELECT origin,horizon,target,issued_at,reference,predictions,actual,"""+extra+"""
          FROM rolling_forecast_v1 WHERE version=%s AND frame=%s ORDER BY origin DESC,horizon LIMIT 10000""",(VERSION,frame)).fetchall()
    if cadence=="5":rows=[r for r in rows if int(r[0].timestamp())%300==0]
    newest=rows[0][0] if rows else None
    latest=[dict(zip(("origin","horizon","target","issued_at","reference","predictions","actual","learning"),r)) for r in rows if r[0]==newest]
    output=[]
    for h in range(1,6):
        group=[r for r in rows if r[1]==h and r[6] is not None]
        # Stratify by minute within target timeframe; avoid treating overlapping forecasts as independent.
        phases=[]
        for phase in sorted({int(r[0].timestamp())%FRAMES[frame]//60 for r in group}):
            cohort=[(r[5],r[6],r[4]) for r in group if int(r[0].timestamp())%FRAMES[frame]//60==phase]
            phases.append(dict(minute_phase=phase,models={k:stats(cohort,k) for k in ALL_MODELS}))
        output.append(dict(horizon=h,models={k:stats([(r[5],r[6],r[4]) for r in group],k) for k in ALL_MODELS},phases=phases))
    for entry in output:
        group=[r for r in rows if r[1]==entry["horizon"] and r[6] is not None and KEY in r[5]]
        entry["learned_matched"]={k:stats([(r[5],r[6],r[4]) for r in group],k) for k in ALL_MODELS}
        for phase in entry["phases"]:
            subset=[r for r in group if int(r[0].timestamp())%FRAMES[frame]//60==phase["minute_phase"]]
            phase["learned_matched"]={k:stats([(r[5],r[6],r[4]) for r in subset],k) for k in ALL_MODELS}
    for entry in output:
        group=[r for r in rows if r[1]==entry["horizon"] and r[6] is not None and RIDGE_KEY in r[5]]
        entry["ridge_matched"]={k:stats([(r[5],r[6],r[4]) for r in group],k) for k in ALL_MODELS}
        for phase in entry["phases"]:
            subset=[r for r in group if int(r[0].timestamp())%FRAMES[frame]//60==phase["minute_phase"]]
            phase["ridge_matched"]={k:stats([(r[5],r[6],r[4]) for r in subset],k) for k in ALL_MODELS}
    review={}
    for h in range(1,6):
        group=[r for r in rows if r[1]==h and r[6] is not None]
        seen=set();recent=[]
        for r in group:
            if r[2] in seen:continue
            seen.add(r[2]);recent.append(dict(zip(("origin","horizon","target","issued_at","reference","predictions","actual","learning"),r)))
            if len(recent)==20:break
        review[str(h)]=list(reversed(recent))
    return Response(dict(status="RESEARCH_ONLY",version=VERSION,timeframe=frame,cadence_minutes=int(cadence),monitor=dict(m[1],checked_at=m[0]) if m else None,
        latest=latest,stats=output,review=review,ridge=ridge,learning_minimum=MIN_SAMPLES,recorded_origins=len({r[0] for r in rows}),pending=sum(r[6] is None for r in rows),
        note="Five aligned timeframe closes, refreshed at verified M1 origins. Includes dedicated rolling Ridge shadow predictions when an eligible artifact exists; standard Ridge and DQN unchanged. Overlapping observations are descriptive only; phase groups separate different time-to-target. Latest 2000 origins. No backfill or trading decisions."))
