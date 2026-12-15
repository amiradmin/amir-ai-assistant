"""V18 isolated scheduled candidate training. Never writes active model tables."""
import logging,time
from psycopg.types.json import Jsonb
from threadpoolctl import threadpool_limits
from assistant.timescale_store import connection
from assistant.kalman_rl_artifacts import train,digest

VERSION="v18-r1"
MIN_NEW=100
MIN_AGE=86400
CHECK_SECONDS=3600
SCHEMA="""CREATE TABLE IF NOT EXISTS retraining_candidate_v1(
 candidate_id TEXT PRIMARY KEY,created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 recipe TEXT NOT NULL,training_cutoff TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS retraining_monitor_v1(
 id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS retraining_attempt_v1(
 id BIGSERIAL PRIMARY KEY,started_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 finished_at TIMESTAMPTZ,status TEXT NOT NULL,details JSONB NOT NULL
);"""
def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO retraining_monitor_v1 VALUES(1,clock_timestamp(),%s)
       ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",
       (Jsonb(dict(status=status,recipe=VERSION,minimum_new=MIN_NEW,minimum_age_seconds=MIN_AGE,check_seconds=CHECK_SECONDS,**kw)),))
def cycle():
    # Session lock survives commits while training outside a database transaction.
    with connection() as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(847218)").fetchone()[0]:return
        conn.execute("""UPDATE retraining_attempt_v1 SET status='INTERRUPTED',finished_at=clock_timestamp()
            WHERE status='TRAINING'""")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        latest=conn.execute("""SELECT created_at,payload FROM retraining_candidate_v1 WHERE recipe=%s
            ORDER BY created_at DESC LIMIT 1""",(VERSION,)).fetchone()
        baseline=None
        if not latest and conn.execute("SELECT to_regclass('kalman_rl_artifact_v1')").fetchone()[0]:
            baseline=conn.execute("SELECT created_at,payload FROM kalman_rl_artifact_v1 ORDER BY created_at DESC LIMIT 1").fetchone()
        previous=latest or baseline
        last_end=previous[1]["data_end"] if previous else 0
        # Count only closed EA candles with post-close receipt since previous training end.
        new=conn.execute("""SELECT count(*) FROM market_bars b WHERE b.symbol='XAUUSD_l' AND b.timeframe='M15'
            AND b.source='ea_utc' AND b.time+interval '15 minutes'>to_timestamp(%s)
            AND b.time+interval '15 minutes'<=%s AND EXISTS(SELECT 1 FROM market_ingestion_events e
              WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
              AND e.received_at>=b.time+interval '15 minutes' AND e.received_at<=%s)""",(last_end,cutoff,cutoff)).fetchone()[0]
        age=(cutoff-previous[0]).total_seconds() if previous else None
        info=dict(new_verified_candles=new,previous_data_end=last_end or None,previous_age_seconds=age,
                  previous_source="CANDIDATE" if latest else "FROZEN_BASELINE" if baseline else None)
        attempt=conn.execute("SELECT started_at FROM retraining_attempt_v1 ORDER BY started_at DESC LIMIT 1").fetchone()
        if attempt and (cutoff-attempt[0]).total_seconds()<MIN_AGE:
            monitor(conn,"WAITING_FOR_RETRY_INTERVAL",**info);return
        if new<MIN_NEW or (age is not None and age<MIN_AGE):
            monitor(conn,"WAITING_FOR_NEW_DATA" if new<MIN_NEW else "WAITING_FOR_INTERVAL",**info);return
        # Preserve barriers for invalid EA receipts; historical CSV remains explicitly retrospective.
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::BIGINT,b.close,
            CASE WHEN b.source='historical_csv' THEN b.source
            WHEN b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e
              WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time
              AND e.source='ea_utc' AND e.received_at>=b.time+interval '15 minutes' AND e.received_at<=%s)
            THEN b.source ELSE 'unverified' END
            FROM market_bars b WHERE b.symbol='XAUUSD_l' AND b.timeframe='M15'
            AND b.time+interval '15 minutes'<=%s ORDER BY b.time DESC LIMIT 6000""",(cutoff,cutoff)).fetchall()
        bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
        info.update(training_bars=len(bars),training_cutoff=cutoff.isoformat(),verified_bars=sum(b["source"]=="ea_utc" for b in bars),
                    historical_csv_bars=sum(b["source"]=="historical_csv" for b in bars),input_digest=digest(bars))
        run=conn.execute("INSERT INTO retraining_attempt_v1(status,details) VALUES('TRAINING',%s) RETURNING id",(Jsonb(info),)).fetchone()[0]
        monitor(conn,"TRAINING",attempt_id=run,**info);conn.commit()
        try:
            with threadpool_limits(limits=1):payload=train(bars)
            if payload is None:raise ValueError("Insufficient eligible samples or chronological splits")
            if payload["data_end"]<=last_end or not payload["replay_parity"]:raise ValueError("Candidate did not advance training data or failed parity")
            key=digest(payload)
            conn.execute("""INSERT INTO retraining_candidate_v1(candidate_id,recipe,training_cutoff,payload)
                VALUES(%s,%s,%s,%s) ON CONFLICT(candidate_id) DO NOTHING""",(key,VERSION,cutoff,Jsonb(payload)))
            saved=conn.execute("SELECT payload FROM retraining_candidate_v1 WHERE candidate_id=%s",(key,)).fetchone()[0]
            if digest(saved)!=key:raise ValueError("Candidate integrity check failed")
            details=dict(info,candidate_id=key,samples=payload["samples"],diagnostic_n=payload["diagnostic_n"],
                         diagnostic_mae_bps=payload["diagnostic_mae_bps"])
            conn.execute("UPDATE retraining_attempt_v1 SET status='SAVED',finished_at=clock_timestamp(),details=%s WHERE id=%s",(Jsonb(details),run))
            monitor(conn,"CANDIDATE_SAVED",**details);conn.commit()
        except Exception as exc:
            conn.rollback();logging.exception("V18 training failed")
            details=dict(info,error=type(exc).__name__+": "+str(exc)[:300])
            conn.execute("UPDATE retraining_attempt_v1 SET status='FAILED',finished_at=clock_timestamp(),details=%s WHERE id=%s",(Jsonb(details),run))
            monitor(conn,"TRAINING_FAILED",**details);conn.commit()
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:logging.exception("V18 scheduler cycle failed")
        time.sleep(CHECK_SECONDS)
if __name__=="__main__":main()
