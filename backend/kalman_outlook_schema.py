SCHEMA = """
CREATE TABLE IF NOT EXISTS kalman_outlook_v1 (
 frame TEXT NOT NULL, origin TIMESTAMPTZ NOT NULL, horizon INTEGER NOT NULL CHECK(horizon BETWEEN 1 AND 5),
 target TIMESTAMPTZ NOT NULL, issued_at TIMESTAMPTZ NOT NULL,
 reference DOUBLE PRECISION NOT NULL CHECK(reference>0),
 predicted DOUBLE PRECISION NOT NULL CHECK(predicted>0),
 actual DOUBLE PRECISION, evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(frame,origin,horizon), CHECK(issued_at>=origin AND issued_at<target)
);
CREATE INDEX IF NOT EXISTS kalman_outlook_pending ON kalman_outlook_v1(frame,target) WHERE actual IS NULL;
"""

SHADOW_SCHEMA = """
CREATE TABLE IF NOT EXISTS kalman_learning_monitor (
 frame TEXT PRIMARY KEY, checked_at TIMESTAMPTZ NOT NULL, payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS kalman_shadow_models (
 frame TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(), payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS kalman_shadow_model_versions (
 frame TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL, payload JSONB NOT NULL,
 PRIMARY KEY(frame,created_at)
);
CREATE TABLE IF NOT EXISTS kalman_shadow_v1 (
 frame TEXT NOT NULL, origin TIMESTAMPTZ NOT NULL, horizon INTEGER NOT NULL CHECK(horizon BETWEEN 1 AND 5),
 target TIMESTAMPTZ NOT NULL, issued_at TIMESTAMPTZ NOT NULL, model_created_at TIMESTAMPTZ NOT NULL,
 reference DOUBLE PRECISION NOT NULL CHECK(reference>0),
 predicted DOUBLE PRECISION NOT NULL CHECK(predicted>0),
 original DOUBLE PRECISION NOT NULL CHECK(original>0),
 actual DOUBLE PRECISION, evaluated_at TIMESTAMPTZ,
 PRIMARY KEY(frame,origin,horizon), CHECK(issued_at>=origin AND issued_at<target)
);
ALTER TABLE kalman_shadow_v1 ADD COLUMN IF NOT EXISTS lower_bound DOUBLE PRECISION;
ALTER TABLE kalman_shadow_v1 ADD COLUMN IF NOT EXISTS upper_bound DOUBLE PRECISION;
ALTER TABLE kalman_shadow_v1 ADD COLUMN IF NOT EXISTS adaptive_lower_bound DOUBLE PRECISION;
ALTER TABLE kalman_shadow_v1 ADD COLUMN IF NOT EXISTS adaptive_upper_bound DOUBLE PRECISION;
CREATE INDEX IF NOT EXISTS kalman_shadow_pending ON kalman_shadow_v1(frame,target) WHERE actual IS NULL;
"""
