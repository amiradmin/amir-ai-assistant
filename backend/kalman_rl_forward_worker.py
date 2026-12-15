"""Record matched frozen RL forecasts; never execute trades or retrain automatically."""
import logging
import time
from datetime import datetime,timezone
from math import isfinite
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection,fetch_bars
from assistant.kalman_rl_forward import load_agents,recent_tail,forecasts,STEP
from backend.kalman_rl_artifacts import SCHEMA as ARTIFACT_SCHEMA

SCHEMA="""CREATE TABLE IF NOT EXISTS kalman_rl_forward_v1(
    origin TIMESTAMPTZ NOT NULL,
    horizon INTEGER NOT NULL CHECK(horizon BETWEEN 1 AND 5),
    target TIMESTAMPTZ NOT NULL,
    issued_at TIMESTAMPTZ NOT NULL,
    artifact_id TEXT NOT NULL REFERENCES kalman_rl_artifact_v1(artifact_id),
    reference DOUBLE PRECISION NOT NULL CHECK(reference>0),
    predictions JSONB NOT NULL,
    actions JSONB NOT NULL,
    actual DOUBLE PRECISION,
    evaluated_at TIMESTAMPTZ,
    PRIMARY KEY(origin,horizon),
    CHECK(target=origin+horizon*interval '15 minutes'),
    CHECK(issued_at>=origin AND issued_at<origin+interval '15 minutes')
);
CREATE TABLE IF NOT EXISTS kalman_rl_forward_monitor(
    id INTEGER PRIMARY KEY CHECK(id=1),
    checked_at TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL
);"""

def utc(t):return datetime.fromtimestamp(t,timezone.utc)

def monitor(conn,status,**kw):
    conn.execute("""INSERT INTO kalman_rl_forward_monitor VALUES(1,clock_timestamp(),%s)
      ON CONFLICT(id) DO UPDATE SET checked_at=clock_timestamp(),payload=EXCLUDED.payload""",
      (Jsonb(dict(status=status,**kw)),))

def evaluate(conn):
    conn.execute("""UPDATE kalman_rl_forward_v1 f SET actual=b.close,evaluated_at=clock_timestamp()
      FROM market_bars b WHERE f.actual IS NULL AND f.target<=clock_timestamp()
      AND b.symbol='XAUUSD_l' AND b.timeframe='M15' AND b.source='ea_utc'
      AND b.time=f.target-interval '15 minutes' AND b.close>0
      AND EXISTS(SELECT 1 FROM market_ingestion_events e WHERE e.symbol=b.symbol
      AND e.timeframe=b.timeframe AND e.candle_open=b.time AND e.source='ea_utc'
      AND e.received_at>=f.target AND e.received_at<=clock_timestamp())""")

def cycle():
    with connection() as conn:evaluate(conn)
    with connection() as conn:
        now=conn.execute("SELECT EXTRACT(EPOCH FROM clock_timestamp())").fetchone()[0]
        now=float(now)
        history=recent_tail(fetch_bars(conn,"XAUUSD_l","M15",180),now)
        origin=history[-1]["time"]+STEP if history else None
        if origin is None or not origin<=now<origin+STEP or len(history)<40:
            monitor(conn,"WAITING_FOR_CLOSED_HISTORY",available=len(history),required=40,origin=origin)
            return
        saved=conn.execute("""SELECT artifact_id,created_at,payload FROM kalman_rl_artifact_v1
          WHERE created_at<=%s ORDER BY created_at DESC,artifact_id DESC LIMIT 1""",(utc(origin),)).fetchone()
        if not saved:
            monitor(conn,"WAITING_FOR_ARTIFACT",origin=origin,available=len(history))
            return
        key,created,payload=saved
        if payload["data_end"]>origin:
            monitor(conn,"ARTIFACT_AFTER_ORIGIN",origin=origin,artifact_id=key)
            return
        conn.execute("SELECT pg_advisory_xact_lock(847201)")
        existing=conn.execute("SELECT count(*) FROM kalman_rl_forward_v1 WHERE origin=%s",(utc(origin),)).fetchone()[0]
        if existing:
            monitor(conn,"RECORDED" if existing==5 else "INCOMPLETE_COHORT",origin=origin,available=len(history))
            return
        # Require receipt after the reference candle closed, before issuance.
        reference=history[-1]["close"]
        receipt=conn.execute("""SELECT EXISTS(SELECT 1 FROM market_ingestion_events
          WHERE symbol='XAUUSD_l' AND timeframe='M15' AND source='ea_utc'
          AND candle_open=%s AND received_at>=%s AND received_at<=clock_timestamp())""",
          (utc(origin-STEP),utc(origin))).fetchone()[0]
        if not receipt:
            monitor(conn,"WAITING_FOR_REFERENCE_RECEIPT",origin=origin)
            return
        prices,actions=forecasts(history,load_agents(key,payload))
        # Optional paired existing live Ridge: never substitute retrospective predictions.
        ridge=conn.execute("""SELECT horizon,predicted,reference FROM kalman_shadow_v1
          WHERE frame='M15' AND origin=%s AND issued_at>=origin
          AND issued_at<origin+interval '15 minutes' AND issued_at<=clock_timestamp()
          ORDER BY horizon""",(utc(origin),)).fetchall()
        if len(ridge)==5 and all(h==i and r==reference and isfinite(p) and p>0 for i,(h,p,r) in enumerate(ridge,1)):
            prices["RIDGE_RECORDED"]=[p for _,p,_ in ridge]
        issued=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if not origin<=issued.timestamp()<origin+STEP:
            monitor(conn,"MISSED_ISSUE_WINDOW",origin=origin)
            return
        for h in range(1,6):
            conn.execute("""INSERT INTO kalman_rl_forward_v1
              (origin,horizon,target,issued_at,artifact_id,reference,predictions,actions)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
              (utc(origin),h,utc(origin+h*STEP),issued,key,reference,
               Jsonb({name:v[h-1] for name,v in prices.items()}),Jsonb(actions)))
        monitor(conn,"RECORDED",origin=origin,artifact_id=key,available=len(history),models=list(prices))
        logging.info("Recorded RL cohort %s %s",utc(origin),key[:12])

def main():
    logging.basicConfig(level=logging.INFO)
    with connection() as conn:
        conn.execute(ARTIFACT_SCHEMA)
        conn.execute(SCHEMA)
    while True:
        try:cycle()
        except Exception:
            logging.exception("RL forward cycle failed")
            try:
                with connection() as conn:monitor(conn,"ERROR")
            except Exception:logging.exception("Monitor write failed")
        time.sleep(15)

if __name__=="__main__":main()
