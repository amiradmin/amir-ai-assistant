"""Read-only V26 minute-origin forecasts and matched outcome diagnostics."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.rolling_forecast import VERSION,FRAMES,MODELS
from backend.kalman_rl_forward import stats
from assistant.rolling_ensemble import KEY,MIN_SAMPLES
ALL_MODELS=(*MODELS,KEY)

@api_view(["GET"])
def performance(request):
    frame=request.query_params.get("timeframe","M5")
    if frame not in FRAMES:return Response({"detail":"M5 and M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("rolling_forecast_v1","rolling_forecast_monitor")):
            return Response(dict(status="WAITING_FOR_WORKER",timeframe=frame,latest=[],stats=[]))
        m=conn.execute("SELECT checked_at,payload FROM rolling_forecast_monitor WHERE id=1").fetchone()
        learning_exists=conn.execute("SELECT EXISTS(SELECT 1 FROM information_schema.columns WHERE table_name='rolling_forecast_v1' AND column_name='learning')").fetchone()[0]
        extra="learning" if learning_exists else "NULL::jsonb"
        rows=conn.execute("""SELECT origin,horizon,target,issued_at,reference,predictions,actual,"""+extra+"""
          FROM rolling_forecast_v1 WHERE version=%s AND frame=%s ORDER BY origin DESC,horizon LIMIT 10000""",(VERSION,frame)).fetchall()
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
    review={}
    for h in range(1,6):
        group=[r for r in rows if r[1]==h and r[6] is not None]
        seen=set();recent=[]
        for r in group:
            if r[2] in seen:continue
            seen.add(r[2]);recent.append(dict(zip(("origin","horizon","target","issued_at","reference","predictions","actual","learning"),r)))
            if len(recent)==20:break
        review[str(h)]=list(reversed(recent))
    return Response(dict(status="RESEARCH_ONLY",version=VERSION,timeframe=frame,monitor=dict(m[1],checked_at=m[0]) if m else None,
        latest=latest,stats=output,review=review,learning_minimum=MIN_SAMPLES,recorded_origins=len({r[0] for r in rows}),pending=sum(r[6] is None for r in rows),
        note="Five aligned timeframe closes, refreshed at verified M1 origins. Fixed damped Kalman slope recipes; not retrained Ridge or DQN. Overlapping observations are descriptive only; phase groups separate different time-to-target. Latest 2000 origins. No backfill or trading decisions."))
