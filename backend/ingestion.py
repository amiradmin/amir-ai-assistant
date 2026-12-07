from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant import timescale_store as store

SCHEMA = """CREATE TABLE IF NOT EXISTS market_ingestion_events (
 id BIGSERIAL PRIMARY KEY, received_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 symbol TEXT NOT NULL, timeframe TEXT NOT NULL, candle_open TIMESTAMPTZ NOT NULL,
 operation TEXT NOT NULL, source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS market_ingestion_recent ON market_ingestion_events(received_at DESC,id DESC);
CREATE TABLE IF NOT EXISTS market_ingestion_start (id INTEGER PRIMARY KEY, started_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp());
INSERT INTO market_ingestion_start(id) VALUES(1) ON CONFLICT DO NOTHING;
CREATE OR REPLACE FUNCTION record_market_ingestion() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO market_ingestion_events(symbol,timeframe,candle_open,operation,source)
 VALUES(NEW.symbol,NEW.timeframe,NEW.time,TG_OP,NEW.source);
 RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS market_ingestion_audit ON market_bars;
CREATE TRIGGER market_ingestion_audit AFTER INSERT OR UPDATE ON market_bars
FOR EACH ROW EXECUTE FUNCTION record_market_ingestion();
"""

@api_view(["GET"])
def live_ingestion(request):
    try:
        minutes = int(request.query_params.get("minutes", "5"))
        if minutes not in (1, 4, 5, 15, 30, 60):
            raise ValueError()
    except ValueError:
        return Response({"detail": "Invalid window"}, status=422)
    symbol = request.query_params.get("symbol", "XAUUSD_l")
    try:
        store.validate_request(symbol, "M1", 1)
    except ValueError:
        return Response({"detail": "Invalid symbol"}, status=422)
    with store.connection() as conn:
        now, started = conn.execute("SELECT now(), started_at FROM market_ingestion_start WHERE id=1").fetchone()
        rows = conn.execute("""SELECT timeframe, count(*) FILTER (WHERE operation='INSERT'),
            count(*) FILTER (WHERE operation='UPDATE'), max(received_at)
            FROM market_ingestion_events WHERE symbol=%s AND received_at > %s - %s * interval '1 minute'
            AND received_at <= %s GROUP BY timeframe""", (symbol, now, minutes, now)).fetchall()
        events = conn.execute("""SELECT id,received_at,timeframe,candle_open,operation,source
            FROM market_ingestion_events WHERE symbol=%s AND received_at > %s - %s * interval '1 minute'
            AND received_at <= %s ORDER BY received_at DESC,id DESC LIMIT 50""", (symbol, now, minutes, now)).fetchall()
    counts = {tf: {"inserted": 0, "updated": 0, "last_write": None} for tf in store.TIMEFRAMES}
    for tf, inserted, updated, last in rows:
        counts[tf] = dict(inserted=inserted, updated=updated, last_write=last)
    return Response({"as_of": now, "tracking_since": started, "minutes": minutes, "symbol": symbol,
        "counts": counts, "events": [dict(zip(("id","received_at","timeframe","candle_open","operation","source"), row)) for row in events]})
