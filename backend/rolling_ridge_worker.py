"""Train V26.3 separately from latency-sensitive live issuance."""
import logging,time,hashlib,json
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.rolling_ridge import train,RECIPE
SCHEMA="""CREATE TABLE IF NOT EXISTS rolling_ridge_artifact(
 artifact_id TEXT PRIMARY KEY,created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),payload JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS rolling_ridge_monitor(id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL);"""
def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO rolling_ridge_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(dict(status=status,**kw)),))
def cycle():
    with connection() as conn:
        if not conn.execute("SELECT pg_try_advisory_xact_lock(847263)").fetchone()[0]:return
        now=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        saved=conn.execute("SELECT artifact_id,created_at,payload FROM rolling_ridge_artifact ORDER BY created_at DESC LIMIT 1").fetchone()
        if saved and (now-saved[1]).total_seconds()<21600:
            monitor(conn,"READY",artifact_id=saved[0]);return
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::bigint,b.close FROM market_bars b
          WHERE b.symbol='XAUUSD_l' AND b.timeframe='M1' AND b.time<=%s-interval '1 minute'
          AND b.close>0 AND b.close<'Infinity'::float8 AND (b.source='historical_csv' OR
          (b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe
          AND e.candle_open=b.time AND e.source='ea_utc' AND e.received_at>=b.time+interval '1 minute' AND e.received_at<=%s)))
          ORDER BY b.time DESC LIMIT 20000""",(now,now)).fetchall()
        if len(raw)<800:monitor(conn,"WAITING_FOR_HISTORY",available=len(raw));return
        if saved and raw[0][0]+60-saved[2]["data_end"]<300*60:
            monitor(conn,"READY_WAITING_FOR_NEW_DATA",artifact_id=saved[0]);return
        from datetime import datetime,timezone
        start=datetime.fromtimestamp(raw[-1][0],timezone.utc)
        truth={}
        for frame,minutes in (("M5",5),("M15",15)):
            rows=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::bigint,b.close FROM market_bars b
              WHERE b.symbol='XAUUSD_l' AND b.timeframe=%s AND b.time>=%s AND b.time+%s*interval '1 minute'<=%s
              AND b.close>0 AND b.close<'Infinity'::float8 AND (b.source='historical_csv' OR
              (b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe
              AND e.candle_open=b.time AND e.source='ea_utc' AND e.received_at>=b.time+%s*interval '1 minute' AND e.received_at<=%s)))""",(frame,start,minutes,now,minutes,now)).fetchall()
            truth.update({(frame,t+minutes*60):p for t,p in rows})
        try:payload=train(list(reversed(raw)),truth)
        except ValueError as e:monitor(conn,"WAITING_FOR_SAMPLES",detail=str(e),available=len(raw));return
        key=hashlib.sha256(json.dumps(payload,sort_keys=True,allow_nan=False).encode()).hexdigest()
        conn.execute("INSERT INTO rolling_ridge_artifact(artifact_id,payload) VALUES(%s,%s) ON CONFLICT DO NOTHING",(key,Jsonb(payload)))
        monitor(conn,"READY",artifact_id=key,available=len(raw))
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:logging.exception("Rolling Ridge training failed")
        time.sleep(300)
if __name__=="__main__":main()
