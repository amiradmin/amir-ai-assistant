"""Train and persist an immutable frozen RL model cohort in PostgreSQL."""
import argparse
import logging
from psycopg.types.json import Jsonb
from threadpoolctl import threadpool_limits
from assistant.timescale_store import connection
from assistant.kalman_rl_artifacts import train,digest,FORMAT

SCHEMA="""CREATE TABLE IF NOT EXISTS kalman_rl_artifact_v1 (
    artifact_id TEXT PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    payload JSONB NOT NULL
)"""

def build():
    with connection() as conn:
        conn.execute(SCHEMA)
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        payload=train(bars)
    if payload is None:raise RuntimeError("Insufficient eligible data or splits")
    key=digest(payload)
    with connection() as conn:
        conn.execute("""INSERT INTO kalman_rl_artifact_v1(artifact_id,payload)
            VALUES(%s,%s) ON CONFLICT(artifact_id) DO NOTHING""",(key,Jsonb(payload)))
        created,saved=conn.execute("SELECT created_at,payload FROM kalman_rl_artifact_v1 WHERE artifact_id=%s",(key,)).fetchone()
        if digest(saved)!=key:raise RuntimeError("Stored artifact integrity check failed")
    return {"artifact_id":key,"created_at":created.isoformat(),"format":FORMAT,
            "samples":saved["samples"],"fit_end":saved["fit_end"],"data_end":saved["data_end"],
            "diagnostic_n":saved["diagnostic_n"],"diagnostic_mae_bps":saved["diagnostic_mae_bps"],
            "agents":[{k:v for k,v in a.items() if k!="weights"} for a in saved["agents"]],
            "replay_parity":saved["replay_parity"],"status":"RESEARCH_ONLY"}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train",action="store_true",required=True)
    parser.parse_args()
    import json
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(build(),indent=2))

if __name__=="__main__":
    main()
