"""Forward-only directional research worker and immutable forecast records."""
import logging
import time
import uuid
from datetime import datetime,timezone
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection,fetch_bars
from assistant.directional_shadow import train,live_features,predict,NAMES,VERSION,COST,HORIZON
from threadpoolctl import threadpool_limits

SCHEMA="""
CREATE TABLE IF NOT EXISTS directional_shadow_versions (
 id TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 target_end TIMESTAMPTZ NOT NULL, metadata JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS directional_shadow_forecasts (
 model TEXT NOT NULL, origin TIMESTAMPTZ NOT NULL, target TIMESTAMPTZ NOT NULL,
 issued_at TIMESTAMPTZ NOT NULL, version_id TEXT NOT NULL REFERENCES directional_shadow_versions(id),
 reference DOUBLE PRECISION NOT NULL, probabilities JSONB NOT NULL, action INTEGER NOT NULL CHECK(action BETWEEN -1 AND 1),
 expected_bps DOUBLE PRECISION NOT NULL, cost_bps DOUBLE PRECISION NOT NULL,
 actual DOUBLE PRECISION, evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(model,origin), CHECK(issued_at>=origin AND issued_at<origin+interval '15 minutes'),
 CHECK(target=origin+interval '75 minutes'));
CREATE TABLE IF NOT EXISTS directional_shadow_monitor (
 id INTEGER PRIMARY KEY CHECK(id=1), checked_at TIMESTAMPTZ NOT NULL, payload JSONB NOT NULL);
"""
def utc(t): return datetime.fromtimestamp(t,timezone.utc)

def publish(status,**kwargs):
    with connection() as conn:
        conn.execute("""INSERT INTO directional_shadow_monitor VALUES(1,clock_timestamp(),%s)
        ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(dict(status=status,**kwargs)),))

def training_data():
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes' ORDER BY time DESC LIMIT 20000""").fetchall()
        primary=[dict(zip(("time","open","high","low","close","volume","source"),r)) for r in reversed(raw)]
        contexts={}
        if primary:
            for frame,step in (("M5",300),("H1",3600)):
                raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source FROM market_bars
                   WHERE symbol='XAUUSD_l' AND timeframe=%s AND time>=to_timestamp(%s)
                   AND time<=to_timestamp(%s) ORDER BY time DESC LIMIT 350000""",
                   (frame,primary[0]["time"]-80*step,primary[-1]["time"]+900-step)).fetchall()
                contexts[frame]=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    return primary,contexts

def fit():
    publish("TRAINING")
    primary,contexts=training_data()
    if not primary: return None
    with threadpool_limits(limits=1):
        bundle=train(primary,contexts)
    if bundle is None: return None
    version=uuid.uuid4().hex
    meta={k:bundle[k] for k in ("version","samples","width","thresholds","selected")}
    meta["weights"]=bundle["weights"].tolist()
    with connection() as conn:
        created=conn.execute("""INSERT INTO directional_shadow_versions(id,target_end,metadata)
          VALUES(%s,%s,%s) RETURNING created_at""",(version,utc(bundle["target_end"]),Jsonb(meta))).fetchone()[0]
    return version,created,bundle

def evaluate(conn):
    conn.execute("""UPDATE directional_shadow_forecasts f SET actual=b.close,evaluated_at=clock_timestamp()
      FROM market_bars b WHERE f.actual IS NULL AND f.target<=clock_timestamp()
      AND b.symbol='XAUUSD_l' AND b.timeframe='M15' AND b.source='ea_utc' AND b.close>0
      AND b.time=f.target-interval '15 minutes'
      AND EXISTS (SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe
        AND e.candle_open=b.time AND e.source='ea_utc' AND e.received_at>=f.target AND e.received_at<=clock_timestamp())""")

def cycle(saved):
    with connection() as conn:
        evaluate(conn)
        if saved is None: return "NO_MODEL"
        version,created,bundle=saved
        now=conn.execute("SELECT extract(epoch from clock_timestamp())").fetchone()[0]
        primary=fetch_bars(conn,"XAUUSD_l","M15",180)
        closed=[b for b in primary if b["time"]+900<=now]
        if not closed: return "NO_CLOSED_DATA"
        origin=closed[-1]["time"]+900
        if not origin<=now<origin+900: return "STALE_DATA"
        if created.timestamp()>origin or bundle["target_end"]>origin: return "WAIT_NEXT_ORIGIN"
        if conn.execute("SELECT 1 FROM directional_shadow_forecasts WHERE origin=%s LIMIT 1",(utc(origin),)).fetchone():
            return "RECORDED"
        contexts={f:fetch_bars(conn,"XAUUSD_l",f,180) for f in ("M5","H1")}
        inputs=live_features(closed,contexts,origin)
        if inputs is None: return "WARMUP_OR_DATA_GAP"
        x,reference=inputs
        with threadpool_limits(limits=1):
            predictions=predict(bundle,x)
        if predictions is None: return "INVALID_FEATURES"
        # One transaction and one issuance timestamp for the whole cohort.
        issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not utc(origin)<=issued<utc(origin+900): return "MISSED_DEADLINE"
        for name,p in predictions.items():
            conn.execute("""INSERT INTO directional_shadow_forecasts
              (model,origin,target,issued_at,version_id,reference,probabilities,action,expected_bps,cost_bps)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
              (name,utc(origin),utc(origin+4500),issued,version,reference,Jsonb(p["probabilities"]),p["action"],p["expected_bps"],COST))
        return "RECORDED"

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:
        conn.execute(SCHEMA)
    saved=None; attempted=-3600
    from concurrent.futures import ThreadPoolExecutor
    pool=ThreadPoolExecutor(max_workers=1); pending=None
    while True:
        try:
            if pending is not None and pending.done():
                try: saved=pending.result()
                finally: pending=None
            if saved is None and pending is None and time.monotonic()-attempted>=300:
                attempted=time.monotonic(); pending=pool.submit(fit)
            status=cycle(saved)
            publish("TRAINING" if pending is not None else status,version_id=saved[0] if saved else None,
                    mode="SHADOW_ONLY",horizon=HORIZON)
        except Exception:
            logging.exception("Directional shadow cycle failed")
            publish("ERROR")
        time.sleep(15)

if __name__=="__main__": main()
