"""V20 persistent monitoring-only drift ledger."""
import logging,time
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.market_drift import VERSION,check,volatility,regimes,errors,strategy
from assistant.strategy_forward import STRATEGIES
from assistant.kalman_rl_forward import recent_tail
SCHEMA="""CREATE TABLE IF NOT EXISTS market_drift_monitor(id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS market_drift_event(
 id BIGSERIAL PRIMARY KEY,created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 version TEXT NOT NULL,scope TEXT NOT NULL,status TEXT NOT NULL,payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS market_drift_state(
 version TEXT NOT NULL,scope TEXT NOT NULL,status TEXT NOT NULL,PRIMARY KEY(version,scope)
);"""
def publish(conn,payload):
    conn.execute("""INSERT INTO market_drift_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(payload),))
def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847220)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::BIGINT,b.close,
            CASE WHEN b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e
              WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
              AND e.received_at>=b.time+interval '15 minutes' AND e.received_at<=%s)
            THEN 'ea_utc' ELSE 'unverified' END
            FROM market_bars b WHERE b.symbol='XAUUSD_l' AND b.timeframe='M15'
            AND b.time+interval '15 minutes'<=%s ORDER BY b.time DESC LIMIT 1000""",(cutoff,cutoff)).fetchall()
        bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
        tail=recent_tail(bars,cutoff.timestamp())
        age=cutoff.timestamp()-bars[-1]["time"]-900 if bars else None
        quality=check("data_quality","STALE_OR_CLOSED_SESSION" if age is None or age>=900 else "INSUFFICIENT_EVIDENCE" if len(tail)<40 else "STABLE",
            available=len(tail),required=40,latest_close_age_seconds=age)
        checks=[quality,volatility(bars)]
        artifact=None
        if conn.execute("SELECT to_regclass('kalman_rl_forward_v1')").fetchone()[0]:
            row=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
            artifact=row[0] if row else None
            rows=conn.execute("""SELECT origin,target,reference,predictions,actual FROM kalman_rl_forward_v1
                WHERE artifact_id=%s AND horizon=5 AND actual IS NOT NULL AND evaluated_at<=%s AND target<=%s
                ORDER BY origin DESC LIMIT 2000""",(artifact,cutoff,cutoff)).fetchall()[::-1] if artifact else []
        else:rows=[]
        for key in ("DQN_V4","DQN_V5","ORIGINAL","ADAPTIVE"):checks.append(errors(rows,key))
        present=conn.execute("SELECT to_regclass('strategy_forward_v1')").fetchone()[0]
        regime_rows=conn.execute("""SELECT pattern->>'regime' FROM strategy_forward_v1 WHERE version='v15-r1'
            AND strategy='pullback' AND issued_at<=%s ORDER BY origin DESC LIMIT 240""",(cutoff,)).fetchall()[::-1] if present else []
        checks.append(regimes([r[0] for r in regime_rows]))
        for key in STRATEGIES:
            rows=conn.execute("""SELECT outcome->>'net_bps' FROM strategy_forward_v1 WHERE version='v15-r1'
                AND strategy=%s AND selected AND outcome ? 'gross_bps' AND evaluated_at<=%s AND target_at<=%s
                ORDER BY origin DESC LIMIT 60""",(key,cutoff,cutoff)).fetchall()[::-1] if present else []
            checks.append(strategy(key,[float(r[0]) for r in rows]))
        for item in checks:
            scope=item["name"]
            if scope in ("DQN_V4","DQN_V5","ORIGINAL","ADAPTIVE"):scope+=":"+(artifact or "none")
            old=conn.execute("SELECT status FROM market_drift_state WHERE version=%s AND scope=%s",(VERSION,scope)).fetchone()
            if not old or old[0]!=item["status"]:
                conn.execute("INSERT INTO market_drift_event(version,scope,status,payload) VALUES(%s,%s,%s,%s)",(VERSION,scope,item["status"],Jsonb(item)))
                conn.execute("""INSERT INTO market_drift_state VALUES(%s,%s,%s)
                    ON CONFLICT(version,scope) DO UPDATE SET status=EXCLUDED.status""",(VERSION,scope,item["status"]))
        publish(conn,dict(status="MONITORING",version=VERSION,artifact_id=artifact,checks=checks,
            drift_count=sum(v["status"]=="DRIFT" for v in checks),automatic_retraining_trigger=False))
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V20 drift cycle failed")
            try:
                with connection() as conn:publish(conn,dict(status="ERROR",version=VERSION,checks=[],automatic_retraining_trigger=False))
            except Exception:logging.exception("Monitor write failed")
        time.sleep(60)
if __name__=="__main__":main()
