SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_trade_setup (
    provider TEXT NOT NULL, analysis_at BIGINT NOT NULL, payload JSONB NOT NULL,
    PRIMARY KEY (provider, analysis_at)
);
CREATE TABLE IF NOT EXISTS manual_trade_monitor (
    provider TEXT PRIMARY KEY, payload JSONB NOT NULL
);
-- Existing deployments contain only Gemini setups and monitor snapshots.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute WHERE attrelid='manual_trade_setup'::regclass
        AND attname='provider' AND NOT attisdropped
    ) THEN
        ALTER TABLE manual_trade_setup ADD COLUMN provider TEXT NOT NULL DEFAULT 'gemini';
        ALTER TABLE manual_trade_setup ALTER COLUMN provider DROP DEFAULT;
        ALTER TABLE manual_trade_setup DROP CONSTRAINT manual_trade_setup_pkey;
        ALTER TABLE manual_trade_setup ADD PRIMARY KEY (provider, analysis_at);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute WHERE attrelid='manual_trade_monitor'::regclass
        AND attname='provider' AND NOT attisdropped
    ) THEN
        ALTER TABLE manual_trade_monitor ADD COLUMN provider TEXT NOT NULL DEFAULT 'gemini';
        ALTER TABLE manual_trade_monitor ALTER COLUMN provider DROP DEFAULT;
        ALTER TABLE manual_trade_monitor DROP COLUMN singleton;
        ALTER TABLE manual_trade_monitor ADD PRIMARY KEY (provider);
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS manual_trade_provider_observing
    ON manual_trade_setup (provider, analysis_at)
    WHERE payload->'outcome'->>'status'='OBSERVING';
"""
