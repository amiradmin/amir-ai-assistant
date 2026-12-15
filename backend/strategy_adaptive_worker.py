"""Prospective V16 selection ledger, independent from execution."""
import logging,time
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.strategy_forward import VERSION as SOURCE_VERSION
from assistant.strategy_adaptive import VERSION,select
SCHEMA="""CREATE TABLE IF NOT EXISTS strategy_adaptive_v1(
 version TEXT NOT NULL,source_version TEXT NOT NULL,origin TIMESTAMPTZ NOT NULL,
 issued_at TIMESTAMPTZ NOT NULL,entry_at TIMESTAMPTZ NOT NULL,target_at TIMESTAMPTZ NOT NULL,
 decision JSONB NOT NULL,PRIMARY KEY(version,source_version,origin),
 CHECK(issued_at>=origin AND issued_at<entry_at));
CREATE TABLE IF NOT EXISTS strategy_adaptive_monitor(id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL);"""
def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO strategy_adaptive_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(dict(status=status,**kw)),))
def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847216)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not conn.execute("SELECT to_regclass('strategy_forward_v1')").fetchone()[0]:
            monitor(conn,"WAITING_FOR_SOURCE");return
        rows=conn.execute("""SELECT origin,entry_at,target_at,strategy,pattern,selected
            FROM strategy_forward_v1 WHERE version=%s AND origin<=%s AND entry_at>%s AND issued_at<=%s
            ORDER BY origin,strategy""",(SOURCE_VERSION,cutoff,cutoff,cutoff)).fetchall()
        if len(rows)!=6 or len({r[0] for r in rows})!=1:
            monitor(conn,"WAITING_FOR_CURRENT_SOURCE");return
        origin,entry,target=rows[0][:3]
        if conn.execute("SELECT 1 FROM strategy_adaptive_v1 WHERE version=%s AND source_version=%s AND origin=%s",(VERSION,SOURCE_VERSION,origin)).fetchone():
            monitor(conn,"RECORDED",origin=origin.isoformat());return
        history={}
        # No outcome from the current origin; use only actually matured, evaluated records.
        past=conn.execute("""SELECT origin,strategy,pattern->>'regime',outcome->>'gross_bps'
            FROM strategy_forward_v1 WHERE version=%s AND selected AND origin<%s
            AND target_at<=%s AND evaluated_at<=%s AND outcome ? 'gross_bps'
            ORDER BY evaluated_at,origin,strategy""",(SOURCE_VERSION,origin,cutoff,cutoff)).fetchall()
        for o,k,regime,gross in past:
            history.setdefault(k,[]).append((o,regime,float(gross)))
        busy=conn.execute("""SELECT 1 FROM strategy_adaptive_v1 WHERE version=%s AND source_version=%s
            AND target_at>%s AND decision->>'strategy' IS NOT NULL LIMIT 1""",(VERSION,SOURCE_VERSION,entry)).fetchone() is not None
        decision=select([(r[3],r[4],r[5]) for r in rows],history,busy)
        issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not origin<=issued<entry:
            monitor(conn,"MISSED_ISSUE_WINDOW");return
        conn.execute("""INSERT INTO strategy_adaptive_v1 VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (VERSION,SOURCE_VERSION,origin,issued,entry,target,Jsonb(decision)))
        monitor(conn,"RECORDED",origin=origin.isoformat(),side=decision["side"])
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V16 cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)
if __name__=="__main__":main()
