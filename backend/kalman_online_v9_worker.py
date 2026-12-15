"""V9 forward-only expert ensemble, separate from the existing forecast worker."""
import logging
import time
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.kalman_online_v9 import CORE,RIDGE,initial,update,forecast
from backend.kalman_rl_forward_worker import SCHEMA as SOURCE_SCHEMA
from backend.kalman_rl_artifacts import SCHEMA as ARTIFACT_SCHEMA

SCHEMA="""CREATE TABLE IF NOT EXISTS kalman_online_v9_state(
 artifact_id TEXT NOT NULL, cohort TEXT NOT NULL, horizon INTEGER NOT NULL,
 payload JSONB NOT NULL, PRIMARY KEY(artifact_id,cohort,horizon)
);
CREATE TABLE IF NOT EXISTS kalman_online_v9_seen(
 origin TIMESTAMPTZ NOT NULL,horizon INTEGER NOT NULL,
 cohort TEXT NOT NULL, PRIMARY KEY(origin,horizon,cohort)
);
CREATE TABLE IF NOT EXISTS kalman_online_v9_forecast(
 origin TIMESTAMPTZ NOT NULL,horizon INTEGER NOT NULL,cohort TEXT NOT NULL,
 artifact_id TEXT NOT NULL,target TIMESTAMPTZ NOT NULL,issued_at TIMESTAMPTZ NOT NULL,
 reference DOUBLE PRECISION NOT NULL,predictions JSONB NOT NULL,weights JSONB NOT NULL,
 learned_n INTEGER NOT NULL,PRIMARY KEY(origin,horizon,cohort),
 CHECK(horizon BETWEEN 1 AND 5),
 CHECK(target=origin+horizon*interval '15 minutes'),
 CHECK(issued_at>=origin AND issued_at<origin+interval '15 minutes')
);
CREATE TABLE IF NOT EXISTS kalman_online_v9_monitor(
 id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL
);"""
COHORTS={"CORE":CORE,"RIDGE_MATCHED":RIDGE}

def state(conn,key,cohort,h,names):
    row=conn.execute("""SELECT payload FROM kalman_online_v9_state
        WHERE artifact_id=%s AND cohort=%s AND horizon=%s""",(key,cohort,h)).fetchone()
    return row[0] if row else initial(names)

def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO kalman_online_v9_monitor VALUES(1,clock_timestamp(),%s)
        ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",
        (Jsonb(dict(status=status,**kw)),))

def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847209)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        # Bound each batch. Arrival/evaluation order is deterministic; each
        # outcome updates each eligible cohort once, atomically with state.
        learned=0
        for cohort,names in COHORTS.items():
            rows=conn.execute("""SELECT f.origin,f.horizon,f.artifact_id,f.predictions,f.actual,f.reference
                FROM kalman_rl_forward_v1 f
                WHERE f.actual>0 AND f.target<=%s AND f.evaluated_at<=%s
                AND f.predictions ?& %s::text[]
                AND NOT EXISTS(SELECT 1 FROM kalman_online_v9_seen s
                    WHERE s.origin=f.origin AND s.horizon=f.horizon AND s.cohort=%s)
                ORDER BY f.evaluated_at,f.origin,f.horizon LIMIT 2000""",
                (cutoff,cutoff,list(names),cohort)).fetchall()
            states={}
            for origin,h,key,p,a,r in rows:
                k=(key,h)
                if k not in states:states[k]=state(conn,key,cohort,h,names)
                states[k]=update(states[k],p,a,r,names)
                conn.execute("INSERT INTO kalman_online_v9_seen VALUES(%s,%s,%s)",(origin,h,cohort))
                learned+=1
            for (key,h),value in states.items():
                conn.execute("""INSERT INTO kalman_online_v9_state VALUES(%s,%s,%s,%s)
                    ON CONFLICT(artifact_id,cohort,horizon) DO UPDATE SET payload=EXCLUDED.payload""",
                    (key,cohort,h,Jsonb(value)))
        # Only the still-open issue window; never fill missed origins.
        rows=conn.execute("""SELECT origin,horizon,target,artifact_id,reference,predictions
            FROM kalman_rl_forward_v1 WHERE issued_at<=%s AND origin<=%s
            AND origin+interval '15 minutes'>%s ORDER BY origin,horizon""",
            (cutoff,cutoff,cutoff)).fetchall()
        if len(rows)!=5 or len({v[0] for v in rows})!=1 or [v[1] for v in rows]!=list(range(1,6)):
            monitor(conn,"WAITING_FOR_CURRENT_SOURCE",updates_this_cycle=learned)
            return
        origin=rows[0][0];recorded=[]
        for cohort,names in COHORTS.items():
            if not all(all(k in row[5] for k in names) for row in rows):continue
            if conn.execute("SELECT 1 FROM kalman_online_v9_forecast WHERE origin=%s AND cohort=%s LIMIT 1",(origin,cohort)).fetchone():
                recorded.append(cohort);continue
            issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
            if not 0<=(issued-origin).total_seconds()<900:continue
            for o,h,target,key,ref,p in rows:
                current=state(conn,key,cohort,h,names)
                adaptive,fixed,w=forecast(current,p,names)
                predictions={k:p[k] for k in names}
                predictions.update(V9_ADAPTIVE=adaptive,EQUAL_WEIGHT=fixed)
                conn.execute("""INSERT INTO kalman_online_v9_forecast
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (o,h,cohort,key,target,issued,ref,Jsonb(predictions),Jsonb(w),current["n"]))
            recorded.append(cohort)
        monitor(conn,"RECORDED" if recorded else "MISSED_ISSUE_WINDOW",origin=origin.isoformat(),
                cohorts=recorded,updates_this_cycle=learned)

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:
        conn.execute(ARTIFACT_SCHEMA)
        conn.execute(SOURCE_SCHEMA)
        conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V9 online cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("V9 monitor failed")
        time.sleep(15)

if __name__=="__main__":main()
