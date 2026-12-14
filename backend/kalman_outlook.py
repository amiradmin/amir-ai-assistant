"""Forward-only five-candle Kalman ledger, independent of browser sessions."""
from datetime import datetime, timezone
from math import isfinite
import logging
import time
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection, fetch_bars
from .kalman_analysis import annotate_bars, INTERVALS

from .kalman_outlook_schema import SCHEMA
def utc(t):
    return datetime.fromtimestamp(t, timezone.utc)

def projection(bars, frame, now, scheduled_gap=None, minimum=20):
    from assistant.kalman_sessions import adjacent
    step = INTERVALS[frame]
    recent = bars[-minimum:]
    if len(recent) != minimum or any(b.get("source") != "ea_utc" or not isfinite(b["close"]) or b["close"] <= 0 for b in recent):
        return None
    if any(not adjacent(a["time"],b["time"],step,scheduled_gap) for a,b in zip(recent,recent[1:])):
        return None
    last = recent[-1]
    origin = last["time"]+step
    if not origin <= now < origin+step:
        return None
    k = last.get("kalman") or {}
    if not k.get("ready") or not all(isinstance(k.get(key),(int,float)) and isfinite(k[key]) for key in ("filtered_price","slope_bps_per_bar","slope_std_bps","trend_score")) or k["slope_std_bps"]<=0:
        return None
    predictions = [k["filtered_price"]*(1+h*k["slope_bps_per_bar"]/10000) for h in range(1,6)]
    if not all(isfinite(p) and p>0 for p in predictions):
        return None
    return origin,last["close"],predictions

def cycle():
    for frame,step in INTERVALS.items():
        try:
            with connection() as conn:
                now=time.time()
                bars=annotate_bars(fetch_bars(conn,"XAUUSD_l",frame,180),frame,now=now)
                forecast=projection(bars,frame,now)
                if forecast:
                    origin,reference,predictions=forecast
                    for h,p in enumerate(predictions,1):
                        conn.execute("""INSERT INTO kalman_outlook_v1(frame,origin,horizon,target,issued_at,reference,predicted)
                        SELECT %s,%s,%s,%s,clock_timestamp(),%s,%s
                        WHERE clock_timestamp()<%s
                        ON CONFLICT(frame,origin,horizon) DO NOTHING""",
                        (frame,utc(origin),h,utc(origin+h*step),reference,p,utc(origin+step)))
                conn.execute("""UPDATE kalman_outlook_v1 f SET actual=b.close,evaluated_at=clock_timestamp()
                    FROM market_bars b WHERE f.frame=%s AND f.actual IS NULL AND f.target<=clock_timestamp()
                    AND b.symbol='XAUUSD_l' AND b.timeframe=f.frame AND b.source='ea_utc'
                    AND b.time=f.target-(%s * interval '1 second')
                    AND EXISTS (SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe
                      AND e.candle_open=b.time AND e.source='ea_utc' AND e.received_at>=f.target AND e.received_at<=clock_timestamp())
                    """,(frame,step))
        except Exception:
            logging.exception("Kalman outlook cycle failed for %s",frame)

def direction(p,r):
    return (p>r)-(p<r)

def metrics(rows):
    n=len(rows)
    hits=[direction(p,r)==direction(a,r) for p,a,r in rows]
    groups={}
    for d in (-1,1):
        subset=[hit for (p,a,r),hit in zip(rows,hits) if direction(p,r)==d]
        groups[str(d)]={"samples":len(subset),"probability":100*(sum(subset)+1)/(len(subset)+2) if len(subset)>=30 else None}
    return {"n":n,"accuracy":100*sum(hits)/n if n else None,
            "mape":100*sum(abs(p-a)/a for p,a,r in rows)/n if n else None,"directions":groups}

@api_view(["GET"])
def performance(request):
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    with connection() as conn:
        stats=[]
        for h in range(1,6):
            rows=conn.execute("""SELECT predicted,actual,reference FROM kalman_outlook_v1
                WHERE frame=%s AND horizon=%s AND actual>0 AND target<=clock_timestamp()
                ORDER BY origin DESC LIMIT 2000""",(frame,h)).fetchall()
            stats.append(metrics(rows))
    return Response({"timeframe":frame,"stats":stats,"source":"server_recorded_v1"})

@api_view(["GET"])
def backtest(request):
    from assistant.kalman_backtest import replay, summarize
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    step=INTERVALS[frame]
    # Bounded on-demand research; source changes and missing bars reset the replay.
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time <= clock_timestamp()-(%s * interval '1 second')
            ORDER BY time DESC LIMIT 3000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    rows=replay(bars,step)
    return Response({"timeframe":frame,"source":"historical_replay","bars":len(bars),
        "first":utc(bars[0]["time"]).isoformat() if bars else None,
        "last":utc(bars[-1]["time"]).isoformat() if bars else None,
        "stats":[summarize(r,step) for r in rows]})

@api_view(["GET"])
def optimizer(request):
    from assistant.kalman_optimizer import optimize
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    step=INTERVALS[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time <= clock_timestamp()-(%s * interval '1 second')
            ORDER BY time DESC LIMIT 3000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    return Response(dict(optimize(bars,step),timeframe=frame,bars=len(bars)))

@api_view(["GET"])
def learning(request):
    from assistant.kalman_learning import evaluate
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    step=INTERVALS[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time <= clock_timestamp()-(%s * interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    return Response(dict(evaluate(bars,step),timeframe=frame,bars=len(bars),
        first=utc(bars[0]["time"]).isoformat() if bars else None,
        last=utc(bars[-1]["time"]).isoformat() if bars else None))

@api_view(["GET"])
def shadow_performance(request):
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    with connection() as conn:
        saved=conn.execute("SELECT created_at,payload FROM kalman_shadow_models WHERE frame=%s",(frame,)).fetchone()
        monitor=conn.execute("SELECT checked_at,payload FROM kalman_learning_monitor WHERE frame=%s",(frame,)).fetchone()
        from assistant.kalman_learning import feature_profile
        from assistant.kalman_sessions import tail
        from .kalman_sessions import session_gap
        step=INTERVALS[frame]
        now=time.time()
        bars=fetch_bars(conn,"XAUUSD_l",frame,180)
        version=saved[1].get("version") if saved else None
        adaptive=version in ("ridge-adaptive-v4","ridge-m15-v5")
        minimum,warmup,_=feature_profile(step,version=="ridge-m15-v5") if adaptive else (40,20,())
        gap=session_gap(conn) if version in ("ridge-session-v3","ridge-adaptive-v4","ridge-m15-v5") else None
        recent=tail([b for b in bars if b["time"]+step<=now],step,gap)
        last=bars[-1] if bars else None
        origin=last["time"]+step if last else None
        if not saved:
            reason="NO_TRAINED_MODEL"
        elif not last:
            reason="NO_CANDLES"
        elif last.get("source")!="ea_utc":
            reason="UNVERIFIED_SOURCE"
        elif not origin<=now<origin+step:
            reason="STALE_OR_UNCLOSED"
        elif len(recent)<minimum:
            reason="WARMUP_OR_DATA_GAP"
        elif saved[0].timestamp()>origin or saved[1]["target_end"]>origin:
            reason="WAIT_NEXT_ORIGIN"
        else:
            reason="INPUTS_READY"
        readiness={"status":reason,"available":len(recent),"required":minimum,"warmup":warmup,"origin":origin}
        stats=[]
        for h in range(1,6):
            rows=conn.execute("""SELECT predicted,original,actual,reference FROM kalman_shadow_v1
                WHERE frame=%s AND horizon=%s AND actual>0 ORDER BY origin DESC LIMIT 2000""",(frame,h)).fetchall()
            n=len(rows)
            mae=lambda i: sum(abs(r[i]-r[2]) for r in rows)/n if n else None
            acc=lambda i: 100*sum(direction(r[i],r[3])==direction(r[2],r[3]) for r in rows)/n if n else None
            stats.append({"horizon":h,"n":n,"ridge_mae":mae(0),"original_mae":mae(1),"baseline_mae":mae(3),
                          "ridge_accuracy":acc(0),"original_accuracy":acc(1)})
        current_stats=[]
        if saved:
            for h in range(1,6):
                rows=conn.execute("""SELECT predicted,original,actual,reference FROM kalman_shadow_v1
                    WHERE frame=%s AND horizon=%s AND model_created_at=%s AND actual>0 ORDER BY origin DESC LIMIT 2000""",(frame,h,saved[0])).fetchall()
                n=len(rows)
                current_stats.append({"horizon":h,"n":n,
                    "ridge_mae":sum(abs(p-a) for p,o,a,r in rows)/n if n else None,
                    "original_mae":sum(abs(o-a) for p,o,a,r in rows)/n if n else None,
                    "baseline_mae":sum(abs(r-a) for p,o,a,r in rows)/n if n else None,
                    "ridge_accuracy":100*sum(direction(p,r)==direction(a,r) for p,o,a,r in rows)/n if n else None})
        latest=conn.execute("""SELECT horizon,predicted,original,target,origin,reference,model_created_at,issued_at,lower_bound,upper_bound,adaptive_lower_bound,adaptive_upper_bound FROM kalman_shadow_v1
            WHERE frame=%s AND origin=(SELECT max(origin) FROM kalman_shadow_v1 WHERE frame=%s)
            ORDER BY horizon""",(frame,frame)).fetchall()
        coverage=conn.execute("""SELECT horizon,count(*),avg((actual BETWEEN lower_bound AND upper_bound)::int)::double precision
            FROM kalman_shadow_v1 WHERE frame=%s AND actual>0 AND evaluated_at IS NOT NULL AND lower_bound IS NOT NULL AND upper_bound IS NOT NULL
            GROUP BY horizon ORDER BY horizon""",(frame,)).fetchall()
        paired=conn.execute("""SELECT horizon,count(*),
            avg((actual BETWEEN lower_bound AND upper_bound)::int)::double precision,
            avg((actual BETWEEN adaptive_lower_bound AND adaptive_upper_bound)::int)::double precision,
            avg(upper_bound-lower_bound),avg(adaptive_upper_bound-adaptive_lower_bound)
            FROM kalman_shadow_v1 WHERE frame=%s AND actual>0 AND evaluated_at IS NOT NULL
            AND lower_bound IS NOT NULL AND upper_bound IS NOT NULL
            AND adaptive_lower_bound IS NOT NULL AND adaptive_upper_bound IS NOT NULL
            GROUP BY horizon ORDER BY horizon""",(frame,)).fetchall()
    return Response({"timeframe":frame,"mode":"SHADOW_ONLY","paired_interval_coverage":[dict(zip(("horizon","n","static_coverage","adaptive_coverage","static_mean_width","adaptive_mean_width"),r)) for r in paired],"uncertainty":saved[1].get("uncertainty") if saved else None,
        "live_interval_coverage":[{"horizon":h,"n":n,"coverage":c} for h,n,c in coverage],"model":None if not saved else
        {"created_at":saved[0],"version":saved[1]["version"],"samples":saved[1]["samples"],"alpha":saved[1]["alpha"],"half_life_days":saved[1].get("half_life_days"),"target_end":saved[1].get("target_end"),"feature_minimum":saved[1].get("feature_minimum"),"warmup":saved[1].get("warmup"),"feature_windows":saved[1].get("feature_windows")},
        "learning_monitor":dict(monitor[1],checked_at=monitor[0]) if monitor else None,"readiness":readiness,"stats":stats,"current_version_stats":current_stats,"historical":saved[1].get("historical",[]) if saved else [],"holdout_start":saved[1].get("holdout_start") if saved else None,"latest":[dict(zip(("horizon","predicted","original","target","origin","reference","model_created_at","issued_at","lower_bound","upper_bound","adaptive_lower_bound","adaptive_upper_bound"),row)) for row in latest]})

def main():
    with connection() as conn:
        conn.execute(SCHEMA)
    while True:
        cycle()
        time.sleep(15)

if __name__=="__main__":
    main()
