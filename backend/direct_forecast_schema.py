SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_forecast_snapshots (
 origin TIMESTAMPTZ PRIMARY KEY, evidence JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_direct_forecasts (
 provider TEXT NOT NULL, frame TEXT NOT NULL, origin TIMESTAMPTZ NOT NULL,
 target TIMESTAMPTZ NOT NULL, issued_at TIMESTAMPTZ NOT NULL,
 model TEXT NOT NULL, reference_close DOUBLE PRECISION NOT NULL,
 predicted_close DOUBLE PRECISION NOT NULL, low DOUBLE PRECISION NOT NULL, high DOUBLE PRECISION NOT NULL,
 actual_close DOUBLE PRECISION, evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(provider,frame,origin),
 CHECK(issued_at>=origin AND issued_at<target),
 CHECK(low>0 AND low<=predicted_close AND predicted_close<=high AND reference_close>0)
);
ALTER TABLE ai_direct_forecasts ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;
CREATE TABLE IF NOT EXISTS ai_model_training_status(model TEXT NOT NULL,frame TEXT NOT NULL,updated_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL,PRIMARY KEY(model,frame));
CREATE INDEX IF NOT EXISTS ai_direct_forecast_pending ON ai_direct_forecasts(target) WHERE actual_close IS NULL;
"""
