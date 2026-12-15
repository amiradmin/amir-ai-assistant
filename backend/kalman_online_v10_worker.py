"""V10 forward directional research. Regime captured at issuance, never reconstructed later."""
import logging
import time
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection,fetch_bars
from assistant.kalman_rl_forward import recent_tail
from assistant.kalman_regime import classify,REGIMES
from assistant.kalman_online_v10 import NAMES,RIDGE_NAMES,MIN_COMPLETED,MIN_REGIME,initial,update,forecast
from backend.kalman_rl_forward_worker import SCHEMA as SOURCE_SCHEMA
from backend.kalman_rl_artifacts import SCHEMA as ARTIFACT_SCHEMA

COHORTS={"CORE":NAMES,"RIDGE_MATCHED":RIDGE_NAMES}
SCHEMA="""CREATE TABLE IF NOT EXISTS kalman_online_v10_state(
 artifact_id TEXT NOT NULL,cohort TEXT NOT NULL,horizon INTEGER NOT NULL,regime TEXT NOT NULL,
 payload JSONB NOT NULL,PRIMARY KEY(artifact_id,cohort,horizon,regime)
);
CREATE TABLE IF NOT EXISTS kalman_online_v10_forecast(
 origin TIMESTAMPTZ NOT NULL,horizon INTEGER NOT NULL,cohort TEXT NOT NULL,artifact_id TEXT NOT NULL,
 target TIMESTAMPTZ NOT NULL,issued_at TIMESTAMPTZ NOT NULL,reference DOUBLE PRECISION NOT NULL,
 regime TEXT NOT NULL,policy_scope TEXT NOT NULL,actions JSONB NOT NULL,weights JSONB NOT NULL,
 scores JSONB NOT NULL,learned_n INTEGER NOT NULL,consumed BOOLEAN NOT NULL DEFAULT FALSE,
 PRIMARY KEY(origin,horizon,cohort),CHECK(horizon BETWEEN 1 AND 5),
 CHECK(target=origin+horizon*interval '15 minutes'),
 CHECK(issued_at>=origin AND issued_at<origin+interval '15 minutes')
);
CREATE TABLE IF NOT EXISTS kalman_online_v10_monitor(
 id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL
);"""

def state(conn,key,cohort,h,regime,names):
    row=conn.execute("""SELECT payload FROM kalman_online_v10_state
       WHERE artifact_id=%s AND cohort=%s AND horizon=%s AND regime=%s""",(key,cohort,h,regime)).fetchone()
    return row[0] if row else initial(names)

def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO kalman_online_v10_monitor VALUES(1,clock_timestamp(),%s)
       ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",
       (Jsonb(dict(status=status,**kw)),))

def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847210)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        rows=conn.execute("""SELECT v.origin,v.horizon,v.cohort,v.artifact_id,v.regime,
            f.predictions,f.actual,v.reference
            FROM kalman_online_v10_forecast v JOIN kalman_rl_forward_v1 f
            ON f.origin=v.origin AND f.horizon=v.horizon AND f.artifact_id=v.artifact_id
            WHERE NOT v.consumed AND f.actual>0 AND f.target<=%s AND f.evaluated_at<=%s
            ORDER BY f.evaluated_at,v.origin,v.horizon,v.cohort LIMIT 2000""",(cutoff,cutoff)).fetchall()
        states={}
        for origin,h,cohort,key,regime,p,a,r in rows:
            names=COHORTS[cohort]
            for scope in ("GLOBAL",regime) if regime in REGIMES else ("GLOBAL",):
                k=(key,cohort,h,scope)
                if k not in states:states[k]=state(conn,*k,names)
                states[k]=update(states[k],p,a,r,names)
            conn.execute("""UPDATE kalman_online_v10_forecast SET consumed=true
                WHERE origin=%s AND horizon=%s AND cohort=%s""",(origin,h,cohort))
        for k,value in states.items():
            conn.execute("""INSERT INTO kalman_online_v10_state VALUES(%s,%s,%s,%s,%s)
               ON CONFLICT(artifact_id,cohort,horizon,regime) DO UPDATE SET payload=EXCLUDED.payload""",(*k,Jsonb(value)))
        source=conn.execute("""SELECT origin,horizon,target,artifact_id,reference,predictions
            FROM kalman_rl_forward_v1 WHERE issued_at<=%s AND origin<=%s
            AND origin+interval '15 minutes'>%s ORDER BY origin,horizon""",(cutoff,cutoff,cutoff)).fetchall()
        if len(source)!=5 or len({v[0] for v in source})!=1 or [v[1] for v in source]!=list(range(1,6)):
            monitor(conn,"WAITING_FOR_CURRENT_SOURCE",updates_this_cycle=len(rows));return
        origin=source[0][0]
        history=recent_tail(fetch_bars(conn,"XAUUSD_l","M15",180),cutoff.timestamp())
        regime="UNKNOWN"
        if history and history[-1]["time"]+900==int(origin.timestamp()) and history[-1]["close"]==source[0][4]:
            candidate=classify(history,900)["regime"]
            if candidate in REGIMES:regime=candidate
        recorded=[]
        for cohort,names in COHORTS.items():
            if not all(all(k in row[5] for k in names) for row in source):continue
            if conn.execute("SELECT 1 FROM kalman_online_v10_forecast WHERE origin=%s AND cohort=%s LIMIT 1",(origin,cohort)).fetchone():
                recorded.append(cohort);continue
            issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
            if not 0<=(issued-origin).total_seconds()<900:continue
            for o,h,target,key,r,p in source:
                global_state=state(conn,key,cohort,h,"GLOBAL",names)
                local=state(conn,key,cohort,h,regime,names) if regime in REGIMES else None
                use_local=local is not None and local["n"]>=MIN_REGIME
                selected=local if use_local else global_state
                actions,w,scores=forecast(selected,p,r,names,global_state["n"]>=MIN_COMPLETED)
                conn.execute("""INSERT INTO kalman_online_v10_forecast
                    (origin,horizon,cohort,artifact_id,target,issued_at,reference,regime,policy_scope,actions,weights,scores,learned_n)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (o,h,cohort,key,target,issued,r,regime,regime if use_local else "GLOBAL",Jsonb(actions),Jsonb(w),Jsonb(scores),global_state["n"]))
            recorded.append(cohort)
        monitor(conn,"RECORDED" if recorded else "MISSED_ISSUE_WINDOW",origin=origin.isoformat(),regime=regime,
                cohorts=recorded,updates_this_cycle=len(rows))

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:
        conn.execute(ARTIFACT_SCHEMA)
        conn.execute(SOURCE_SCHEMA)
        conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V10 cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)

if __name__=="__main__":main()
