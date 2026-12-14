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
