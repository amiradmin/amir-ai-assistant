"""V15.2 prospective ledger; persistent independent strategy windows."""
import logging
import time
from datetime import datetime,timezone,timedelta
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.strategy_forward import VERSION,scan,evaluate
STEP=900
SCHEMA="""CREATE TABLE IF NOT EXISTS strategy_forward_v1(
 version TEXT NOT NULL,origin TIMESTAMPTZ NOT NULL,strategy TEXT NOT NULL,
 issued_at TIMESTAMPTZ NOT NULL,entry_at TIMESTAMPTZ NOT NULL,target_at TIMESTAMPTZ NOT NULL,
 pattern JSONB NOT NULL,selected BOOLEAN NOT NULL,outcome JSONB,evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(version,origin,strategy),CHECK(issued_at>=origin AND issued_at<entry_at),
 CHECK(entry_at=origin+interval '15 minutes'),CHECK(target_at=origin+interval '90 minutes')
);
CREATE INDEX IF NOT EXISTS strategy_forward_pending ON strategy_forward_v1(target_at) WHERE selected AND outcome IS NULL;
CREATE TABLE IF NOT EXISTS strategy_forward_monitor(id INTEGER PRIMARY KEY CHECK(id=1),checked_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL);"""
def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO strategy_forward_monitor VALUES(1,clock_timestamp(),%s)
        ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",(Jsonb(dict(status=status,version=VERSION,**kw)),))
def read_bars(conn,cutoff,start=None,end=None):
    query="""SELECT EXTRACT(EPOCH FROM b.time)::BIGINT,b.open,b.high,b.low,b.close,
        CASE WHEN b.source='ea_utc' AND EXISTS(SELECT 1 FROM market_ingestion_events e
        WHERE e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time
        AND e.source='ea_utc' AND e.received_at>=b.time+interval '15 minutes'
        AND e.received_at<=%s) THEN 'ea_utc' ELSE 'unverified' END
        FROM market_bars b WHERE b.symbol='XAUUSD_l' AND b.timeframe='M15'
        AND b.time+interval '15 minutes'<=%s"""
    if start is None:
        raw=conn.execute(query+" ORDER BY b.time DESC LIMIT 80",(cutoff,cutoff)).fetchall()[::-1]
    else:
        raw=conn.execute(query+" AND b.time>=%s AND b.time<%s ORDER BY b.time",(cutoff,cutoff,start,end)).fetchall()
    return [dict(zip(("time","open","high","low","close","source"),v)) for v in raw]
def cycle():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(847215)")
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        pending=conn.execute("""SELECT origin,strategy,pattern,target_at FROM strategy_forward_v1
            WHERE version=%s AND selected AND outcome IS NULL AND target_at<=%s
            ORDER BY target_at LIMIT 500""",(VERSION,cutoff)).fetchall()
        evaluated=0
        for origin,key,pattern,target in pending:
            result=evaluate(read_bars(conn,cutoff,origin,target),STEP,int(origin.timestamp()),pattern["side"],pattern["atr"])
            if result is None:
                if (cutoff-target).total_seconds()<86400:continue
                result={"status":"UNRESOLVED_DATA","net_bps":None}
            conn.execute("""UPDATE strategy_forward_v1 SET outcome=%s,evaluated_at=clock_timestamp()
                WHERE version=%s AND origin=%s AND strategy=%s AND outcome IS NULL""",(Jsonb(result),VERSION,origin,key))
            evaluated+=1
        result=scan(read_bars(conn,cutoff),STEP,cutoff.timestamp())
        if result["status"]!="RESEARCH_ONLY":
            monitor(conn,result["status"],available=result["available"],required=40,evaluated=evaluated);return
        origin=datetime.fromtimestamp(result["origin"],timezone.utc)
        entry=origin+timedelta(seconds=STEP);target=origin+timedelta(seconds=6*STEP)
        existing=conn.execute("SELECT count(*) FROM strategy_forward_v1 WHERE version=%s AND origin=%s",(VERSION,origin)).fetchone()[0]
        if existing:
            monitor(conn,"RECORDED",origin=origin.isoformat(),available=result["available"],recorded=existing,evaluated=evaluated);return
        issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not origin<=issued<entry:
            monitor(conn,"MISSED_ISSUE_WINDOW",evaluated=evaluated);return
        for row in result["rows"]:
            match=row["status"]=="PATTERN_MATCH" and row["side"] in ("UP","DOWN")
            overlap=match and conn.execute("""SELECT 1 FROM strategy_forward_v1 WHERE version=%s AND strategy=%s
                AND selected AND target_at>%s LIMIT 1""",(VERSION,row["id"],entry)).fetchone() is not None
            pattern=dict(row,atr=result["atr"],reference=result["reference"],regime=result["regime"],
                         selection="SELECTED" if match and not overlap else "OVERLAP" if overlap else "NO_MATCH")
            conn.execute("""INSERT INTO strategy_forward_v1(version,origin,strategy,issued_at,entry_at,target_at,pattern,selected)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",(VERSION,origin,row["id"],issued,entry,target,Jsonb(pattern),match and not overlap))
        monitor(conn,"RECORDED",origin=origin.isoformat(),available=result["available"],recorded=6,evaluated=evaluated)
def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("V15.2 cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)
if __name__=="__main__":main()
