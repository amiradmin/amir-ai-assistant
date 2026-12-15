"""V19 prospective matched frozen model comparison; never promotes artifacts."""
import logging,time
from datetime import datetime,timezone,timedelta
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.kalman_rl_forward import forecasts,load_agents,recent_tail,STEP

VERSION="v19-r1"
SCHEMA="""CREATE TABLE IF NOT EXISTS model_comparison_v1(
 version TEXT NOT NULL,champion TEXT NOT NULL,challenger TEXT NOT NULL,
 origin TIMESTAMPTZ NOT NULL,horizon INTEGER NOT NULL CHECK(horizon BETWEEN 1 AND 5),
 target TIMESTAMPTZ NOT NULL,issued_at TIMESTAMPTZ NOT NULL,
 reference DOUBLE PRECISION NOT NULL CHECK(reference>0),predictions JSONB NOT NULL,
 actual DOUBLE PRECISION,evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(version,champion,challenger,origin,horizon),
 CHECK(target=origin+horizon*interval '15 minutes'),
 CHECK(issued_at>=origin AND issued_at<origin+interval '15 minutes')
);
CREATE INDEX IF NOT EXISTS model_comparison_pending ON model_comparison_v1(target) WHERE actual IS NULL;
CREATE TABLE IF NOT EXISTS model_comparison_monitor(id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS model_comparison_pair(
 version TEXT NOT NULL,champion TEXT NOT NULL,challenger TEXT NOT NULL,
 registered_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(version,champion,challenger)
);"""
def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO model_comparison_monitor VALUES(1,clock_timestamp(),%s)
       ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(dict(status=status,version=VERSION,**kw)),))
def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847219)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        conn.execute("""UPDATE model_comparison_v1 f SET actual=b.close,evaluated_at=clock_timestamp()
            FROM market_bars b WHERE f.actual IS NULL AND f.target<=%s AND b.symbol='XAUUSD_l'
            AND b.timeframe='M15' AND b.source='ea_utc' AND b.close>0 AND b.close<'Infinity'::float8
            AND b.time=f.target-interval '15 minutes' AND EXISTS(SELECT 1 FROM market_ingestion_events e
            WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
            AND e.received_at>=f.target AND e.received_at<=%s)""",(cutoff,cutoff))
        if not all(conn.execute("SELECT to_regclass(%s)",(t,)).fetchone()[0] for t in ("retraining_candidate_v1","kalman_rl_artifact_v1")):
            monitor(conn,"WAITING_FOR_REGISTRY");return
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::BIGINT,b.close,
            CASE WHEN b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e
              WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
              AND e.received_at>=b.time+interval '15 minutes' AND e.received_at<=%s)
            THEN 'ea_utc' ELSE 'unverified' END
            FROM market_bars b WHERE b.symbol='XAUUSD_l' AND b.timeframe='M15'
            AND b.time+interval '15 minutes'<=%s ORDER BY b.time DESC LIMIT 180""",(cutoff,cutoff)).fetchall()
        history=recent_tail([dict(zip(("time","close","source"),r)) for r in reversed(raw)],cutoff.timestamp())
        # Pin the oldest untested candidate to a champion. Later retrains cannot reset the trial.
        pair=conn.execute("""SELECT champion,challenger FROM model_comparison_pair WHERE version=%s
            ORDER BY registered_at DESC LIMIT 1""",(VERSION,)).fetchone()
        if not pair:
            candidate=conn.execute("""SELECT candidate_id,created_at,payload FROM retraining_candidate_v1
                WHERE recipe='v18-r1' AND created_at<=%s ORDER BY created_at,candidate_id LIMIT 1""",(cutoff,)).fetchone()
            if not candidate:
                monitor(conn,"WAITING_FOR_CANDIDATE",available=len(history),required=40);return
            champion=conn.execute("""SELECT artifact_id,created_at,payload FROM kalman_rl_artifact_v1
                WHERE created_at<=%s AND artifact_id<>%s ORDER BY created_at DESC,artifact_id DESC LIMIT 1""",(candidate[1],candidate[0])).fetchone()
            if not champion:
                monitor(conn,"WAITING_FOR_CHAMPION");return
            load_agents(champion[0],champion[2]);load_agents(candidate[0],candidate[2])
            pair=(champion[0],candidate[0])
            conn.execute("INSERT INTO model_comparison_pair(version,champion,challenger) VALUES(%s,%s,%s)",(VERSION,*pair))
        info=dict(champion=pair[0],challenger=pair[1],available=len(history),required=40)
        if len(history)<40:
            monitor(conn,"WAITING_FOR_CLOSED_HISTORY",**info);return
        origin=datetime.fromtimestamp(history[-1]["time"]+STEP,timezone.utc)
        if not origin<=cutoff<origin+timedelta(seconds=STEP):
            monitor(conn,"STALE_HISTORY",**info);return
        base=conn.execute("SELECT created_at,payload FROM kalman_rl_artifact_v1 WHERE artifact_id=%s",(pair[0],)).fetchone()
        new=conn.execute("SELECT created_at,payload FROM retraining_candidate_v1 WHERE candidate_id=%s",(pair[1],)).fetchone()
        if not base or not new or any(r[0]>origin or r[1]["data_end"]>origin.timestamp() for r in (base,new)):
            monitor(conn,"WAITING_FOR_POST_TRAINING_ORIGIN",**info);return
        existing=conn.execute("""SELECT count(*) FROM model_comparison_v1
            WHERE version=%s AND champion=%s AND challenger=%s AND origin=%s""",(VERSION,*pair,origin)).fetchone()[0]
        if existing:
            monitor(conn,"RECORDED" if existing==5 else "INCOMPLETE_COHORT",origin=origin.isoformat(),**info);return
        a,_=forecasts(history,load_agents(pair[0],base[1]))
        b,_=forecasts(history,load_agents(pair[1],new[1]))
        issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not origin<=issued<origin+timedelta(seconds=STEP):
            monitor(conn,"MISSED_ISSUE_WINDOW",**info);return
        for h in range(1,6):
            p={role+"_"+model:values[model][h-1] for role,values in (("CHAMPION",a),("CHALLENGER",b)) for model in ("DQN_V4","DQN_V5")}
            p.update({k:a[k][h-1] for k in ("ORIGINAL","ADAPTIVE","LAST_PRICE")})
            conn.execute("""INSERT INTO model_comparison_v1(version,champion,challenger,origin,horizon,target,issued_at,reference,predictions)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(VERSION,*pair,origin,h,origin+timedelta(seconds=h*STEP),issued,history[-1]["close"],Jsonb(p)))
        monitor(conn,"RECORDED",origin=origin.isoformat(),**info)
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V19 comparison cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)
if __name__=="__main__":main()
