from datetime import datetime, timezone
import re
TIMEFRAMES=("M1","M5","M15","H1","H4")
FIELDS=("symbol","timeframe","time","open","high","low","close","tick_volume","spread")
def connection():
    import psycopg
    return psycopg.connect(connect_timeout=5)
def init_schema(conn):
    conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
    conn.execute("""CREATE TABLE IF NOT EXISTS market_bars (
      symbol TEXT NOT NULL, timeframe TEXT NOT NULL, time TIMESTAMPTZ NOT NULL,
      open DOUBLE PRECISION NOT NULL, high DOUBLE PRECISION NOT NULL,
      low DOUBLE PRECISION NOT NULL, close DOUBLE PRECISION NOT NULL,
      tick_volume BIGINT NOT NULL CHECK(tick_volume>=0), spread INTEGER NOT NULL CHECK(spread>=0),
      PRIMARY KEY(symbol,timeframe,time),
      CHECK(low>0 AND high>=GREATEST(open,close,low) AND low<=LEAST(open,close)))""")
    conn.execute("SELECT create_hypertable('market_bars',by_range('time'),if_not_exists=>TRUE)")
    conn.execute("ALTER TABLE market_bars ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'legacy_unverified'")
def validate_request(symbol,timeframe,limit):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,32}",symbol) or timeframe not in TIMEFRAMES or not 1<=limit<=500:
        raise ValueError("Invalid symbol, timeframe or limit")
def upsert_bars(conn,bars):
    rows=[tuple(datetime.fromtimestamp(b[k],timezone.utc) if k=="time" else b[k] for k in FIELDS) for b in bars]
    with conn.cursor() as cur:
        cur.executemany("""INSERT INTO market_bars (symbol,timeframe,time,open,high,low,close,tick_volume,spread,source) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'ea_utc')
          ON CONFLICT(symbol,timeframe,time) DO UPDATE SET open=EXCLUDED.open,high=EXCLUDED.high,
          low=EXCLUDED.low,close=EXCLUDED.close,tick_volume=EXCLUDED.tick_volume,spread=EXCLUDED.spread,source=EXCLUDED.source""",rows)
    return len(rows)
def fetch_bars(conn,symbol,timeframe,limit):
    validate_request(symbol,timeframe,limit)
    rows=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,spread,source
      FROM market_bars WHERE symbol=%s AND timeframe=%s ORDER BY time DESC LIMIT %s""",(symbol,timeframe,limit)).fetchall()
    return [dict(zip(("time","open","high","low","close","volume","spread","source"),r)) for r in reversed(rows)]
