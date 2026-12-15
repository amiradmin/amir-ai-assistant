from assistant.timescale_store import connection,init_schema
from .recovery_store import SCHEMA as RECOVERY_SCHEMA
from .recovery_clock import CLOCK_SCHEMA
from .ingestion_schema import SCHEMA as INGESTION_SCHEMA
from .manual_setup_schema import SCHEMA as MANUAL_SETUP_SCHEMA
from .entry_execution_schema import EA_POLL_SCHEMA, SCHEMA as MANUAL_ENTRY_SCHEMA
from .direct_forecast_schema import SCHEMA as FORECAST_SCHEMA
from .kalman_outlook_schema import SCHEMA as KALMAN_OUTLOOK_SCHEMA, SHADOW_SCHEMA
from .trading_journal_schema import SCHEMA as JOURNAL_SCHEMA
if __name__=="__main__":
    with connection() as conn:
        init_schema(conn)
        conn.execute(JOURNAL_SCHEMA)
        conn.execute(INGESTION_SCHEMA)
        conn.execute(RECOVERY_SCHEMA)
        conn.execute(CLOCK_SCHEMA)
        conn.execute(MANUAL_SETUP_SCHEMA)
        conn.execute(MANUAL_ENTRY_SCHEMA)
        conn.execute(EA_POLL_SCHEMA)
        conn.execute(FORECAST_SCHEMA)
        conn.execute(KALMAN_OUTLOOK_SCHEMA)
        conn.execute(SHADOW_SCHEMA)
        conn.execute("CREATE TABLE IF NOT EXISTS sentiment_history(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS sentiment_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS ea_snapshot(account TEXT NOT NULL,server TEXT NOT NULL,received_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL,PRIMARY KEY(account,server))")

        conn.execute("CREATE TABLE IF NOT EXISTS gemini_skill_reports(created_at TIMESTAMPTZ PRIMARY KEY DEFAULT now(),payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS gemini_skill_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS openai_sentiment_history(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS openai_sentiment_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS groq_sentiment_history(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS groq_sentiment_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS sentiment_provider_status(provider TEXT PRIMARY KEY,payload JSONB NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS groq_skill_reports(created_at TIMESTAMPTZ PRIMARY KEY DEFAULT now(),payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS groq_skill_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS cloudflare_sentiment_history(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS cloudflare_sentiment_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS cloudflare_skill_reports(created_at TIMESTAMPTZ PRIMARY KEY DEFAULT now(),payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS cloudflare_skill_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS openrouter_sentiment_history(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS openrouter_sentiment_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS openrouter_skill_reports(created_at TIMESTAMPTZ PRIMARY KEY DEFAULT now(),payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS openrouter_skill_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")
