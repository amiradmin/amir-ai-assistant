"""Read-only V26 minute-origin forecasts and matched outcome diagnostics."""
from math import ceil, isfinite
from assistant.rolling_ranges import coverage, VERSION as RANGE_VERSION
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.rolling_forecast import VERSION,FRAMES,MODELS
from backend.kalman_rl_forward import stats
from assistant.rolling_ensemble import KEY,MIN_SAMPLES
from assistant.rolling_ridge import KEY as RIDGE_KEY
from assistant.rolling_horizon import KEY as HORIZON_KEY
from assistant.rolling_regime_ensemble import KEY as REGIME_KEY
from assistant.rolling_bias import KEY as BIAS_KEY
ALL_MODELS=(*MODELS,KEY,RIDGE_KEY,HORIZON_KEY,REGIME_KEY,BIAS_KEY)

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
        rows=conn.execute("""SELECT origin,horizon,target,issued_at,reference,predictions,actual,"""+extra+""",evaluated_at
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
    # Rank complete five-close paths using the same phase, targets and issued model artifact.
    # Reserve the entire forecast window to avoid overlapping outcome windows.
    selection=dict(status="INSUFFICIENT_EVIDENCE",model=None,candidates=[],minimum_paths=30,minimum_dates=5,paths=0,dates=0,preliminary_model=None,preliminary_minimum=10)
    ranges={}
    if newest:
        phase=int(newest.timestamp())%FRAMES[frame]
        by_origin={}
        for r in rows:
            if int(r[0].timestamp())%FRAMES[frame]==phase:by_origin.setdefault(r[0],[]).append(r)
        live_keys=[k for k in ALL_MODELS if k not in ("LAST_PRICE",HORIZON_KEY,REGIME_KEY,BIAS_KEY) and len(latest)==5 and all(k in r["predictions"] for r in latest)]
        live_artifact=(latest[0].get("learning") or {}).get("ridge_artifact") if latest else None
        # First use a common cohort of all available experts; optional models with little
        # forward evidence must not block comparison of the established experts.
        def paths(keys):
            result=[];end=None
            for origin,group in sorted(by_origin.items(),reverse=True):
                if len(group)!=5 or any(r[6] is None or r[8] is None or r[8]>latest[0]["issued_at"] or any(k not in r[5] for k in keys) for r in group):continue
                if "ROLLING_RIDGE" in keys and (not live_artifact or any((r[7] or {}).get("ridge_artifact")!=live_artifact for r in group)):continue
                if "ROLLING_LEARNED" in keys and any((r[7] or {}).get("n",0)<MIN_SAMPLES for r in group):continue
                if end is not None and max(r[2] for r in group)>end:continue
                result.append(group);end=origin
            return result
        for keys in (live_keys,[k for k in live_keys if k not in ("ROLLING_RIDGE","ROLLING_LEARNED")]):
            if not keys:continue
            if "ROLLING_LEARNED" in keys and any((r.get("learning") or {}).get("n",0)<MIN_SAMPLES for r in latest):continue
            common=paths(keys)
            days=len({g[0][0].date() for g in common})
            if len(common)>selection.get("paths",0):selection.update(paths=len(common),dates=days)
            if len(common)<10:continue
            baseline=stats([(r[5],r[6],r[4]) for g in common for r in g],"LAST_PRICE")
            candidates=[]
            for k in keys:
                z=stats([(r[5],r[6],r[4]) for g in common for r in g],k)
                candidates.append(dict(model=k,mae_bps=z["mae_bps"],direction_accuracy=z["direction_accuracy"],
                  eligible=bool(baseline["mae_bps"]>0 and z["mae_bps"]<=.99*baseline["mae_bps"] and z["direction_accuracy"]>=.5)))
            candidates.sort(key=lambda z:(z["mae_bps"],-z["direction_accuracy"],z["model"]))
            winner=next((z for z in candidates if z["eligible"]),None)
            qualified=len(common)>=30 and days>=5
            result=dict(status=("QUALIFIED_RESEARCH_MODEL" if winner else "NO_MODEL_BEATS_GATES") if qualified else "INSUFFICIENT_EVIDENCE",model=winner["model"] if winner and qualified else None,preliminary_model=winner["model"] if winner else None,preliminary_minimum=10,
              candidates=candidates,paths=len(common),dates=days,baseline_mae_bps=baseline["mae_bps"],minimum_paths=30,minimum_dates=5,
              phase=phase//60,origin=newest,cohort=keys)
            if qualified:selection=result;break
            if not selection.get("candidates") or result["paths"]>selection["paths"]:selection=result
        # Empirical symmetric close-error ranges, using only outcomes evaluated before issuance.
        # The current Ridge artifact and ensemble warmup state must match.
        for live in latest:
            h=live["horizon"]
            ranges[str(h)]={}
            for k,p in live["predictions"].items():
                if k not in ALL_MODELS or not isfinite(p) or p<=0:continue
                errors=[]; evidence=[]; end=None
                for origin,group in sorted(by_origin.items(),reverse=True):
                    row=next((r for r in group if r[1]==h),None)
                    if not row or row[6] is None or k not in row[5] or row[2]>=live["issued_at"]:continue
                    if k==RIDGE_KEY and (not live_artifact or (row[7] or {}).get("ridge_artifact")!=live_artifact):continue
                    if k==KEY and (((row[7] or {}).get("n",0)>=MIN_SAMPLES)!=((live.get("learning") or {}).get("n",0)>=MIN_SAMPLES)):continue
                    if k==REGIME_KEY and ((row[7] or {}).get("regime_ensemble") or {}).get("status")!=((live.get("learning") or {}).get("regime_ensemble") or {}).get("status"):continue
                    if k==BIAS_KEY:
                        old=(row[7] or {}).get("bias_correction") or {}
                        new=(live.get("learning") or {}).get("bias_correction") or {}
                        if any(old.get(f)!=new.get(f) for f in ("version","status","base_state")):continue
                        if new.get("base_state")=="REGIME_ADAPTIVE" and old.get("regime")!=new.get("regime"):continue
                    if end is not None and row[2]>end:continue
                    # Evaluation timestamp is read below; do not calibrate on late arrivals.
                    if row[8] is None or row[8]>live["issued_at"]:continue
                    errors.append(abs(row[6]-row[5][k])/row[4])
                    evidence.append((row[5],row[6],row[4]));end=origin
                    if len(errors)>=120:break
                n=len(errors)
                result=dict(n=n,minimum=30,nominal_level=.8,accuracy=stats(evidence,k))
                if n>=30:
                    q=sorted(errors)[min(n-1,ceil(.8*(n+1))-1)]*live["reference"]
                    result.update(lower=max(0,p-q),upper=p+q)
                stored=(live.get("learning") or {}).get("issued_ranges",{}).get(k)
                if stored is not None:
                    result=dict(stored,accuracy=result["accuracy"],recorded_at_issuance=True)
                else:
                    result["recorded_at_issuance"]=False
                ranges[str(h)][k]=result
    # Composite policy scored prospectively, against the same recorded baseline outcomes.
    for entry in output:
        group=[r for r in rows if r[1]==entry["horizon"] and r[6] is not None and HORIZON_KEY in r[5]]
        entry["horizon_matched"]={k:stats([(r[5],r[6],r[4]) for r in group],k) for k in (HORIZON_KEY,"LAST_PRICE")}
        for phase in entry["phases"]:
            subset=[r for r in group if int(r[0].timestamp())%FRAMES[frame]//60==phase["minute_phase"]]
            phase["horizon_matched"]={k:stats([(r[5],r[6],r[4]) for r in subset],k) for k in (HORIZON_KEY,"LAST_PRICE")}
    for entry in output:
        group=[r for r in rows if r[1]==entry["horizon"] and r[6] is not None and REGIME_KEY in r[5]]
        def regime_metrics(g):
            return {k:stats([(r[5],r[6],r[4]) for r in g],k) for k in (REGIME_KEY,KEY,"LAST_PRICE")}
        entry["regime_matched"]=regime_metrics(group)
        entry["regime_active_matched"]=regime_metrics([r for r in group if ((r[7] or {}).get("regime_ensemble") or {}).get("status")=="REGIME_ADAPTIVE"])
        for phase in entry["phases"]:
            subset=[r for r in group if int(r[0].timestamp())%FRAMES[frame]//60==phase["minute_phase"]]
            phase["regime_matched"]=regime_metrics(subset)
            phase["regime_active_matched"]=regime_metrics([r for r in subset if ((r[7] or {}).get("regime_ensemble") or {}).get("status")=="REGIME_ADAPTIVE"])
    for entry in output:
        group=[r for r in rows if r[1]==entry["horizon"] and r[6] is not None and BIAS_KEY in r[5]]
        def bias_metrics(g):
            return {k:stats([(r[5],r[6],r[4]) for r in g],k) for k in (BIAS_KEY,REGIME_KEY,"LAST_PRICE")}
        def active(g):
            return [r for r in g if ((r[7] or {}).get("bias_correction") or {}).get("status")=="CORRECTING"]
        entry["bias_matched"]=bias_metrics(group)
        entry["bias_active_matched"]=bias_metrics(active(group))
        for phase in entry["phases"]:
            subset=[r for r in group if int(r[0].timestamp())%FRAMES[frame]//60==phase["minute_phase"]]
            phase["bias_matched"]=bias_metrics(subset)
            phase["bias_active_matched"]=bias_metrics(active(subset))
    coverage_stats=[]
    for h in range(1,6):
        group=[r for r in rows if r[1]==h]
        phases=sorted({int(r[0].timestamp())%FRAMES[frame]//60 for r in group})
        coverage_stats.append(dict(horizon=h,models={k:coverage(group,k) for k in ALL_MODELS},
            phases=[dict(minute_phase=p,models={k:coverage([r for r in group if int(r[0].timestamp())%FRAMES[frame]//60==p],k) for k in ALL_MODELS}) for p in phases]))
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
        latest=latest,stats=output,review=review,selection=selection,ranges=ranges,coverage=coverage_stats,range_version=RANGE_VERSION,ridge=ridge,learning_minimum=MIN_SAMPLES,recorded_origins=len({r[0] for r in rows}),pending=sum(r[6] is None for r in rows),
        note="Five aligned timeframe closes, refreshed at verified M1 origins. Includes dedicated rolling Ridge shadow predictions when an eligible artifact exists; standard Ridge and DQN unchanged. Overlapping observations are descriptive only; phase groups separate different time-to-target. Latest 2000 origins. No backfill or trading decisions."))
