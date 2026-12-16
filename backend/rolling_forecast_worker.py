"""V26 immutable minute-origin research ledger; no active model changes."""
import time,logging
from datetime import datetime,timezone,timedelta
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.rolling_forecast import VERSION,FRAMES,MIN_BARS,WINDOW,tail,predict
from assistant.rolling_ridge import KEY as RIDGE_KEY,forecast as ridge_forecast
from assistant.rolling_regime import classify
from assistant.rolling_ranges import calibrate
from assistant.rolling_bias import KEY as BIAS_KEY,correct as correct_bias
from assistant.rolling_regime_ensemble import KEY as REGIME_KEY,select as select_regime
from assistant.rolling_horizon import KEY as HORIZON_KEY,choose as choose_horizon
from assistant.rolling_ensemble import KEY,WINDOW as LEARN_WINDOW,weights,blend
SCHEMA="""CREATE TABLE IF NOT EXISTS rolling_forecast_v1(
 version TEXT NOT NULL,frame TEXT NOT NULL CHECK(frame IN ('M5','M15')),
 origin TIMESTAMPTZ NOT NULL,horizon INTEGER NOT NULL CHECK(horizon BETWEEN 1 AND 5),
 target TIMESTAMPTZ NOT NULL,issued_at TIMESTAMPTZ NOT NULL,reference DOUBLE PRECISION NOT NULL CHECK(reference>0),
 predictions JSONB NOT NULL,actual DOUBLE PRECISION,evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(version,frame,origin,horizon),
 CHECK(issued_at>=origin AND issued_at<origin+interval '1 minute' AND issued_at<target)
);
ALTER TABLE rolling_forecast_v1 ADD COLUMN IF NOT EXISTS learning JSONB;
CREATE INDEX IF NOT EXISTS rolling_forecast_learning ON rolling_forecast_v1(version,frame,horizon,origin DESC) WHERE actual IS NOT NULL;
CREATE INDEX IF NOT EXISTS rolling_forecast_pending ON rolling_forecast_v1(target) WHERE actual IS NULL;
CREATE TABLE IF NOT EXISTS rolling_forecast_monitor(id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL);"""
def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO rolling_forecast_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(dict(status=status,version=VERSION,required=MIN_BARS,**kw)),))
def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847226)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        # Evaluate against verified aligned target-frame close, never partial candles.
        conn.execute("""UPDATE rolling_forecast_v1 f SET actual=b.close,evaluated_at=clock_timestamp()
          FROM market_bars b WHERE f.actual IS NULL AND f.target<=%s AND b.symbol='XAUUSD_l'
          AND b.timeframe=f.frame AND b.source='ea_utc' AND b.close>0 AND b.close<'Infinity'::float8
          AND b.time=f.target-CASE WHEN f.frame='M5' THEN interval '5 minutes' ELSE interval '15 minutes' END
          AND EXISTS(SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe
            AND e.candle_open=b.time AND e.source='ea_utc' AND e.received_at>=f.target AND e.received_at<=%s)""",(cutoff,cutoff))
        origin=int(cutoff.timestamp())//60*60
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::BIGINT,b.close,
          CASE WHEN b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e
            WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
            AND e.received_at>=b.time+interval '1 minute' AND e.received_at<=%s) THEN 'ea_utc' ELSE 'unverified' END
          FROM market_bars b WHERE b.symbol='XAUUSD_l' AND b.timeframe='M1'
          AND b.time+interval '1 minute'<=%s ORDER BY b.time DESC LIMIT %s""",(cutoff,cutoff,WINDOW)).fetchall()
        history=tail([dict(zip(("time","close","source"),r)) for r in reversed(raw)],origin)
        info=dict(available=len(history),origin=origin)
        if len(history)<MIN_BARS:monitor(conn,"WARMING_UP",**info);return
        if history[-1]["time"]+60!=origin:monitor(conn,"WAITING_FOR_CURRENT_M1",**info);return
        o=datetime.fromtimestamp(origin,timezone.utc)
        count=conn.execute("SELECT count(*) FROM rolling_forecast_v1 WHERE version=%s AND origin=%s",(VERSION,o)).fetchone()[0]
        if count:monitor(conn,"RECORDED" if count==10 else "INCOMPLETE_COHORT",**info);return
        regime=classify(history)
        rows=[(frame,r) for frame,step in FRAMES.items() for r in predict(history,origin,step)]
        # Only outcomes known by the decision cutoff, strictly earlier origins.
        # A fixed phase/horizon has one origin per target, reducing duplicate labels.
        for frame,r in rows:
            history_rows=conn.execute("""SELECT predictions,actual,reference FROM rolling_forecast_v1
              WHERE version=%s AND frame=%s AND horizon=%s AND origin<%s
              AND actual IS NOT NULL AND evaluated_at<=%s
              AND MOD(EXTRACT(EPOCH FROM origin)::bigint,%s)=%s
              ORDER BY origin DESC LIMIT %s""",(VERSION,frame,r["horizon"],o,cutoff,FRAMES[frame],origin%FRAMES[frame],LEARN_WINDOW)).fetchall()
            w=weights(history_rows)
            r["predictions"][KEY]=blend(r["predictions"],w)
            r["learning"]=dict(regime=regime,n=len(history_rows),weights=w,phase=origin%FRAMES[frame]//60,cutoff=cutoff.isoformat())
        if conn.execute("SELECT to_regclass('rolling_ridge_artifact')").fetchone()[0]:
            artifact=conn.execute("SELECT artifact_id,payload FROM rolling_ridge_artifact WHERE created_at<=%s ORDER BY created_at DESC LIMIT 1",(o,)).fetchone()
            if artifact and artifact[1]["data_end"]<=origin:
                try:
                    prices=[ridge_forecast(artifact[1],history,origin,frame,r["horizon"]) for frame,r in rows]
                    for (_,r),p in zip(rows,prices):
                        r["predictions"][RIDGE_KEY]=p
                        r["learning"]["ridge_artifact"]=artifact[0]
                except (ValueError,KeyError,ArithmeticError):logging.exception("Rolling Ridge inference unavailable")
        for frame,r in rows:
            evidence=conn.execute("""SELECT origin,target,predictions,actual,reference,learning FROM rolling_forecast_v1
              WHERE version=%s AND frame=%s AND horizon=%s AND origin<%s AND target<=%s
              AND actual IS NOT NULL AND evaluated_at<=%s AND MOD(EXTRACT(EPOCH FROM origin)::bigint,%s)=%s
              ORDER BY origin DESC LIMIT 2000""",(VERSION,frame,r["horizon"],o,cutoff,cutoff,FRAMES[frame],origin%FRAMES[frame])).fetchall()
            price,decision=choose_horizon(r["predictions"],r["learning"],evidence)
            r["predictions"][HORIZON_KEY]=price
            r["learning"]["horizon_selector"]=decision
            price,decision=select_regime(r["predictions"],r["learning"],evidence)
            r["predictions"][REGIME_KEY]=price
            r["learning"]["regime_ensemble"]=decision
            price,decision=correct_bias(r["predictions"],r["learning"],evidence)
            r["predictions"][BIAS_KEY]=price
            r["learning"]["bias_correction"]=decision
            r["learning"]["issued_ranges"]=calibrate(r["predictions"],history[-1]["close"],r["learning"],evidence)
        issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not o<=issued<o+timedelta(seconds=60):monitor(conn,"MISSED_ISSUE_WINDOW",**info);return
        for frame,r in rows:
            conn.execute("""INSERT INTO rolling_forecast_v1(version,frame,origin,horizon,target,issued_at,reference,predictions,learning)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(VERSION,frame,o,r["horizon"],datetime.fromtimestamp(r["target"],timezone.utc),issued,history[-1]["close"],Jsonb(r["predictions"]),Jsonb(r["learning"])))
        monitor(conn,"RECORDED",issued_at=issued.isoformat(),**info)
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:logging.exception("V26 rolling forecast cycle failed")
        time.sleep(5)
if __name__=="__main__":main()
