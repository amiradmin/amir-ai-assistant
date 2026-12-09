SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_trade_setup (
    analysis_at BIGINT PRIMARY KEY, payload JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS manual_trade_observing
    ON manual_trade_setup (analysis_at)
    WHERE payload->'outcome'->>'status'='OBSERVING';
CREATE TABLE IF NOT EXISTS manual_trade_monitor (
    singleton BOOLEAN PRIMARY KEY CHECK (singleton), payload JSONB NOT NULL
);
"""
