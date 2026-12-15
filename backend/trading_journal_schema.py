"""Database-only journal schema; safe before Django initialization."""
SCHEMA="""CREATE TABLE IF NOT EXISTS trading_journal_v1(
 id UUID PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 opened_at TIMESTAMPTZ NOT NULL, closed_at TIMESTAMPTZ,
 payload JSONB NOT NULL, ai_context JSONB NOT NULL, closing JSONB,
 CHECK(closed_at IS NULL OR closed_at>=opened_at),
 CHECK((closed_at IS NULL)=(closing IS NULL))
);"""
