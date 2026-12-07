"""Database-only schema; safe to import before Django initialization."""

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
