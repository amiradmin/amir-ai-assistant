"""Independent forward-only Ridge challenger. Original live forecasts remain untouched."""
import logging
import time
from datetime import datetime, timezone
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection, fetch_bars
from assistant.kalman_shadow import train, predict
from backend.kalman_analysis import annotate_bars, INTERVALS
from backend.kalman_outlook import projection, utc
from backend.kalman_outlook_schema import SHADOW_SCHEMA

def ensure_model(frame,step):
    with connection() as conn:
        saved=conn.execute("SELECT created_at,payload FROM kalman_shadow_models WHERE frame=%s",(frame,)).fetchone()
        if saved:
            return saved
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    model=train(bars,step)
    if model is None:
        logging.warning("Shadow %s: insufficient training data",frame)
        return None
    with connection() as conn:
        conn.execute("INSERT INTO kalman_shadow_models(frame,payload) VALUES(%s,%s) ON CONFLICT(frame) DO NOTHING",(frame,Jsonb(model)))
        saved=conn.execute("SELECT created_at,payload FROM kalman_shadow_models WHERE frame=%s",(frame,)).fetchone()
    logging.info("Shadow %s trained on %s origins",frame,model["samples"])
    return saved

def cycle(frame,step,saved):
    with connection() as conn:
        now=time.time()
        bars=fetch_bars(conn,"XAUUSD_l",frame,180)
        recent=[]
        for b in bars:
            if b["source"]!="ea_utc" or b["time"]+step>now:
                recent=[]
                continue
            if recent and b["time"]-recent[-1]["time"]!=step:
                recent=[]
            recent.append(b)
        if saved and len(recent)>=40:
            created,model=saved
            forecast=projection(annotate_bars(bars,frame,now=now),frame,now)
            if forecast:
                origin,reference,original=forecast
                # Same origin and reference; model must predate the forecast origin.
                if created.timestamp()<=origin and model["target_end"]<=origin:
                    prices=predict(model,recent,step)
                    if prices:
                        for h,(p,o) in enumerate(zip(prices,original),1):
                            conn.execute("""INSERT INTO kalman_shadow_v1(frame,origin,horizon,target,issued_at,model_created_at,reference,predicted,original)
                                SELECT %s,%s,%s,%s,clock_timestamp(),%s,%s,%s,%s
                                WHERE clock_timestamp()<%s ON CONFLICT(frame,origin,horizon) DO NOTHING""",
                                (frame,utc(origin),h,utc(origin+h*step),created,reference,p,o,utc(origin+step)))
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
    while True:
        for frame,step in INTERVALS.items():
            try:
                if frame not in models and time.monotonic()-attempted.get(frame,-3600)>=3600:
                    attempted[frame]=time.monotonic()
                    saved=ensure_model(frame,step)
                    if saved:
                        models[frame]=saved
                cycle(frame,step,models.get(frame))
            except Exception:
                logging.exception("Shadow cycle failed for %s",frame)
        time.sleep(15)

if __name__=="__main__":
    main()
