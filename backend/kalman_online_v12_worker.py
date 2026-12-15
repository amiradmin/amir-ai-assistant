"""V12 paper setup ledger. No orders; evaluate only verified future candles."""
import logging
import time
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection,fetch_bars
from assistant.kalman_rl_forward import recent_tail
from assistant.kalman_online_v12 import plan,evaluate

SCHEMA="""CREATE TABLE IF NOT EXISTS kalman_online_v12_setup(
 origin TIMESTAMPTZ NOT NULL,cohort TEXT NOT NULL,artifact_id TEXT NOT NULL,
 issued_at TIMESTAMPTZ NOT NULL,entry_at TIMESTAMPTZ NOT NULL,target_at TIMESTAMPTZ NOT NULL,
 setup JSONB NOT NULL,outcome JSONB,evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(origin,cohort),CHECK(issued_at>=origin AND issued_at<entry_at),
 CHECK(entry_at=origin+interval '15 minutes'),CHECK(target_at=origin+interval '75 minutes')
);
CREATE TABLE IF NOT EXISTS kalman_online_v12_monitor(
 id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL
);"""

def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO kalman_online_v12_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",
      (Jsonb(dict(status=status,**kw)),))

def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847212)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        pending=conn.execute("""SELECT origin,cohort,entry_at,target_at,setup FROM kalman_online_v12_setup
            WHERE outcome IS NULL AND target_at<=%s ORDER BY origin LIMIT 500""",(cutoff,)).fetchall()
        evaluated=0
        for o,c,entry,target,setup in pending:
            bars=[]
            if setup["action"]:
                rows=conn.execute("""SELECT b.time,b.open,b.high,b.low,b.close FROM market_bars b
                    WHERE b.symbol='XAUUSD_l' AND b.timeframe='M15' AND b.source='ea_utc'
                    AND b.time>=%s AND b.time<%s
                    AND EXISTS(SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol
                    AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
                    AND e.received_at>=b.time+interval '15 minutes' AND e.received_at<=%s)
                    ORDER BY b.time""",(entry,target,cutoff)).fetchall()
                if len(rows)!=4 or any((r[0]-entry).total_seconds()!=i*900 for i,r in enumerate(rows)):
                    if (cutoff-target).total_seconds()<86400:continue
                else:bars=[dict(zip(("open","high","low","close"),r[1:])) for r in rows]
            outcome=evaluate(setup,bars)
            conn.execute("""UPDATE kalman_online_v12_setup SET outcome=%s,evaluated_at=clock_timestamp()
                WHERE origin=%s AND cohort=%s AND outcome IS NULL""",(Jsonb(outcome),o,c))
            evaluated+=1
        if not conn.execute("SELECT to_regclass('kalman_online_v11_forecast')").fetchone()[0]:
            monitor(conn,"WAITING_FOR_UPSTREAM_TABLE",evaluated=evaluated);return
        source=conn.execute("""SELECT origin,cohort,artifact_id,reference,decision,target
            FROM kalman_online_v11_forecast WHERE horizon=5 AND issued_at<=%s
            AND origin<=%s AND origin+interval '15 minutes'>%s ORDER BY cohort""",
            (cutoff,cutoff,cutoff)).fetchall()
        recorded=[]
        for o,c,key,ref,decision,target in source:
            if conn.execute("SELECT 1 FROM kalman_online_v12_setup WHERE origin=%s AND cohort=%s",(o,c)).fetchone():
                recorded.append(c);continue
            history=recent_tail(fetch_bars(conn,"XAUUSD_l","M15",180),cutoff.timestamp())
            if not history or history[-1]["time"]+900!=int(o.timestamp()) or history[-1]["close"]!=ref:continue
            setup=plan(ref,decision,history)
            issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
            if not 0<=(issued-o).total_seconds()<900:continue
            conn.execute("""INSERT INTO kalman_online_v12_setup
              (origin,cohort,artifact_id,issued_at,entry_at,target_at,setup)
              VALUES(%s,%s,%s,%s,%s+interval '15 minutes',%s,%s)""",(o,c,key,issued,o,target,Jsonb(setup)))
            recorded.append(c)
        monitor(conn,"RECORDED" if recorded else "WAITING_FOR_V11_SOURCE",cohorts=recorded,
                origin=source[0][0].isoformat() if source else None,evaluated=evaluated)

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V12 cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)

if __name__=="__main__":main()
