"""Record V11 decisions only while the original issuance window is open."""
import logging
import time
from math import isfinite
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection,fetch_bars
from assistant.kalman_rl_forward import recent_tail
from assistant.kalman_regime import classify
from assistant.kalman_online_v11 import decide

SCHEMA="""CREATE TABLE IF NOT EXISTS kalman_online_v11_forecast(
 origin TIMESTAMPTZ NOT NULL,horizon INTEGER NOT NULL,cohort TEXT NOT NULL,
 artifact_id TEXT NOT NULL,target TIMESTAMPTZ NOT NULL,issued_at TIMESTAMPTZ NOT NULL,
 reference DOUBLE PRECISION NOT NULL,decision JSONB NOT NULL,comparators JSONB NOT NULL,
 PRIMARY KEY(origin,horizon,cohort),CHECK(horizon BETWEEN 1 AND 5),
 CHECK(target=origin+horizon*interval '15 minutes'),
 CHECK(issued_at>=origin AND issued_at<origin+interval '15 minutes')
);
CREATE TABLE IF NOT EXISTS kalman_online_v11_monitor(
 id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL
);"""

def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO kalman_online_v11_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",
      (Jsonb(dict(status=status,**kw)),))

def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847211)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not all(conn.execute("SELECT to_regclass(%s)",(table,)).fetchone()[0] for table in
            ("kalman_online_v9_forecast","kalman_online_v10_forecast","kalman_rl_forward_v1")):
            monitor(conn,"WAITING_FOR_UPSTREAM_TABLES");return
        source=conn.execute("""SELECT p.origin,p.horizon,p.cohort,p.artifact_id,p.target,p.reference,
            p.predictions,p.learned_n,d.actions,d.scores,d.learned_n,d.regime,p.issued_at,d.issued_at
            FROM kalman_online_v9_forecast p JOIN kalman_online_v10_forecast d
            ON p.origin=d.origin AND p.horizon=d.horizon AND p.cohort=d.cohort
            AND p.artifact_id=d.artifact_id AND p.target=d.target AND p.reference=d.reference
            WHERE p.origin<=%s AND p.origin+interval '15 minutes'>%s
            AND p.issued_at<=%s AND d.issued_at<=%s ORDER BY p.cohort,p.horizon""",
            (cutoff,cutoff,cutoff,cutoff)).fetchall()
        recorded=[]
        for cohort in ("CORE","RIDGE_MATCHED"):
            rows=[v for v in source if v[2]==cohort]
            if len(rows)!=5 or [v[1] for v in rows]!=list(range(1,6)) or len({(v[0],v[3],v[5],v[11]) for v in rows})!=1:continue
            origin=rows[0][0]
            if conn.execute("SELECT 1 FROM kalman_online_v11_forecast WHERE origin=%s AND cohort=%s LIMIT 1",(origin,cohort)).fetchone():
                recorded.append(cohort);continue
            history=recent_tail(fetch_bars(conn,"XAUUSD_l","M15",180),cutoff.timestamp())
            vol=None
            if history and history[-1]["time"]+900==int(origin.timestamp()) and history[-1]["close"]==rows[0][5]:
                context=classify(history,900)
                if context["regime"]==rows[0][11]:vol=context.get("recent_volatility_bps")
            inputs=[]
            for o,h,c,key,t,r,p,n9,a,s,n10,regime,i9,i10 in rows:
                expert=[v for k,v in p.items() if k not in ("V9_ADAPTIVE","EQUAL_WEIGHT")]
                if not expert or not all(isfinite(v) and v>0 for v in [r,p["V9_ADAPTIVE"],*expert]):break
                inputs.append(dict(price=p["V9_ADAPTIVE"],reference=r,direction=a["V10_DIRECTIONAL"],
                    n9=n9,n10=n10,regime=regime,scores=s,spread_bps=10000*(max(expert)-min(expert))/r))
            if len(inputs)!=5:continue
            decisions=decide(inputs,vol)
            issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
            if not 0<=(issued-origin).total_seconds()<900:continue
            for row,decision in zip(rows,decisions):
                o,h,c,key,t,r,p,n9,a,s,n10,regime,i9,i10=row
                move=decision["expected_move_bps"]
                comparator={"V10_DIRECTIONAL":a["V10_DIRECTIONAL"],"EQUAL_VOTE":a["EQUAL_VOTE"],
                    "V9_DIRECTION":1 if move>3 else -1 if move<-3 else 0,"WAIT":0}
                conn.execute("""INSERT INTO kalman_online_v11_forecast VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (o,h,c,key,t,issued,r,Jsonb(decision),Jsonb(comparator)))
            recorded.append(cohort)
        monitor(conn,"RECORDED" if recorded else "WAITING_FOR_MATCHED_SOURCE",cohorts=recorded,
                origin=source[0][0].isoformat() if source else None)

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V11 cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)

if __name__=="__main__":main()
