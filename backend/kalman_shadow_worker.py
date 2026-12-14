"""Independent forward-only Ridge challenger. Original live forecasts remain untouched."""
import logging
from math import exp, isfinite
import time
from datetime import datetime, timezone
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection, fetch_bars
from assistant.kalman_shadow import train, predict, model_version, interval_bounds, INTERVAL_VERSION
from backend.kalman_analysis import annotate_bars, INTERVALS
from backend.kalman_outlook import projection, utc
from backend.kalman_outlook_schema import SHADOW_SCHEMA
from backend.kalman_sessions import session_gap
from assistant.kalman_sessions import adjacent
from assistant.kalman_learning import feature_profile, examples, eligible_windows
from assistant.kalman import estimate_trend

def ensure_model(frame,step):
    with connection() as conn:
        saved=conn.execute("SELECT created_at,payload FROM kalman_shadow_models WHERE frame=%s",(frame,)).fetchone()
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
        gap=session_gap(conn)
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    cutoff=saved[1]["target_end"] if saved else 0
    eligible=0
    new_eligible=0
    live_eligible=0
    for history,future in eligible_windows(bars,step,gap,adaptive=True,short_m15=True):
        eligible+=1
        if future[-1]["source"]=="ea_utc":
            live_eligible+=1
        if future[-1]["time"]+step>cutoff:
            new_eligible+=1
    age=time.time()-saved[0].timestamp() if saved else None
    current=bool(saved and saved[1].get("version")==model_version(step) and saved[1].get("interval_version")==INTERVAL_VERSION)
    due=not current or (new_eligible>0 and (age>=21600 or (age>=1800 and new_eligible>=30)))
    status={"eligible":eligible,"live_eligible":live_eligible,"new_eligible":new_eligible if saved else None,
            "closed_candles":len(bars),"live_closed_candles":sum(b["source"]=="ea_utc" for b in bars),
            "minimum_new":30,"minimum_age_seconds":1800,"scheduled_seconds":21600,
            "status":"TRAINING" if due and eligible>=500 else "INSUFFICIENT_DATA" if eligible<500 else "MONITORING"}
    def publish(state):
        with connection() as conn:
            conn.execute("""INSERT INTO kalman_learning_monitor(frame,checked_at,payload)
              VALUES(%s,clock_timestamp(),%s) ON CONFLICT(frame) DO UPDATE
              SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(frame,Jsonb(dict(status,status=state))))
    publish(status["status"])
    if not due or eligible<500:
        return saved
    try:
        model=train(bars,step,gap)
    except Exception:
        publish("TRAINING_FAILED")
        raise
    if model is None:
        publish("INSUFFICIENT_SPLITS")
        logging.warning("Shadow %s: insufficient training splits; %s eligible origins",frame,eligible)
        return saved
    if saved and model["target_end"]<=saved[1]["target_end"] and saved[1].get("version")==model_version(step) and saved[1].get("interval_version")==INTERVAL_VERSION:
        return saved
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847199)")
        current=conn.execute("SELECT created_at,payload FROM kalman_shadow_models WHERE frame=%s",(frame,)).fetchone()
        if current and current[1].get("version")==model_version(step) and current[1]["target_end"]>=model["target_end"] and current[1].get("interval_version")==INTERVAL_VERSION:
            return current
        if current:
            conn.execute("INSERT INTO kalman_shadow_model_versions VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(frame,current[0],Jsonb(current[1])))
        saved=conn.execute("""INSERT INTO kalman_shadow_models(frame,payload) VALUES(%s,%s)
            ON CONFLICT(frame) DO UPDATE SET created_at=clock_timestamp(),payload=EXCLUDED.payload
            RETURNING created_at,payload""",(frame,Jsonb(model))).fetchone()
        conn.execute("INSERT INTO kalman_shadow_model_versions VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(frame,saved[0],Jsonb(saved[1])))
    status["new_eligible"]=0
    publish("TRAINED")
    logging.info("Shadow %s trained on %s origins",frame,model["samples"])
    return saved

def cycle(frame,step,saved):
    with connection() as conn:
        now=time.time()
        bars=fetch_bars(conn,"XAUUSD_l",frame,180)
        gap=session_gap(conn) if saved and saved[1].get('version') in ('ridge-session-v3','ridge-adaptive-v4','ridge-m15-v5') else None
        recent=[]
        for b in bars:
            if b["source"]!="ea_utc" or b["time"]+step>now:
                recent=[]
                continue
            if recent and not adjacent(recent[-1]["time"],b["time"],step,gap):
                recent=[]
            recent.append(b)
        adaptive=bool(saved and saved[1].get("version") in ("ridge-adaptive-v4","ridge-m15-v5"))
        minimum,warmup,_=feature_profile(step,saved[1].get('version')=='ridge-m15-v5') if adaptive else (40,20,())
        if saved and len(recent)>=minimum:
            created,model=saved
            # Keep original benchmark strict and unchanged wherever available.
            # For short-window profiles use an explicitly adaptive Kalman comparator.
            if adaptive and step in (3600,14400):
                k=estimate_trend(recent,step,warmup=warmup,scheduled_gap=gap)[-1]
                annotated=[dict(b) for b in recent]
                annotated[-1]["kalman"]=k
                forecast=projection(annotated,frame,now,scheduled_gap=gap,minimum=minimum)
            else:
                forecast=projection(annotate_bars(bars,frame,now=now,scheduled_gap=gap),frame,now,scheduled_gap=gap)
            if forecast:
                origin,reference,original=forecast
                # Same origin and reference; model must predate the forecast origin.
                if created.timestamp()<=origin and model["target_end"]<=origin:
                    prices=predict(model,recent,step,gap)
                    if prices:
                        adaptive_bounds=interval_bounds(model,recent,step,prices,gap)
                        for h,(p,o) in enumerate(zip(prices,original),1):
                            u=model.get("uncertainty") or {}
                            radius=u.get("radius",[])
                            q=radius[h-1] if len(radius)==5 else None
                            lower,upper=(p*exp(-q),p*exp(q)) if isinstance(q,(int,float)) and isfinite(q) and 0<=q<10 else (None,None)
                            adaptive_lower,adaptive_upper=adaptive_bounds[h-1]
                            conn.execute("""INSERT INTO kalman_shadow_v1(frame,origin,horizon,target,issued_at,model_created_at,reference,predicted,original,lower_bound,upper_bound,adaptive_lower_bound,adaptive_upper_bound)
                                SELECT %s,%s,%s,%s,clock_timestamp(),%s,%s,%s,%s,%s,%s,%s,%s
                                WHERE clock_timestamp()<%s ON CONFLICT(frame,origin,horizon) DO NOTHING""",
                                (frame,utc(origin),h,utc(origin+h*step),created,reference,p,o,lower,upper,adaptive_lower,adaptive_upper,utc(origin+step)))
        conn.execute("""UPDATE kalman_shadow_v1 f SET actual=b.close,evaluated_at=clock_timestamp()
            FROM market_bars b WHERE f.frame=%s AND f.actual IS NULL AND f.target<=clock_timestamp()
            AND b.symbol='XAUUSD_l' AND b.timeframe=f.frame AND b.source='ea_utc'
            AND b.time=f.target-(%s*interval '1 second')
            AND EXISTS (SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe
              AND e.candle_open=b.time AND e.source='ea_utc' AND e.received_at>=f.target AND e.received_at<=clock_timestamp())""",(frame,step))

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:
        conn.execute(SHADOW_SCHEMA)
    models={}
    attempted={}
    from concurrent.futures import ThreadPoolExecutor
    pool=ThreadPoolExecutor(max_workers=1)
    pending={}
    while True:
        for frame,step in INTERVALS.items():
            try:
                if frame in pending and pending[frame].done():
                    future=pending.pop(frame)
                    saved=future.result()
                    if saved:
                        models[frame]=saved
                if frame not in pending and time.monotonic()-attempted.get(frame,-21600)>=300:
                    attempted[frame]=time.monotonic()
                    pending[frame]=pool.submit(ensure_model,frame,step)
                cycle(frame,step,models.get(frame))
            except Exception:
                logging.exception("Shadow cycle failed for %s",frame)
        time.sleep(15)

if __name__=="__main__":
    main()
