SCHEMA = """
CREATE TABLE IF NOT EXISTS manual_entry_command (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    provider text NOT NULL,
    setup_id bigint NOT NULL,
    account text NOT NULL,
    server text NOT NULL,
    state text NOT NULL DEFAULT 'QUEUED',
    expires_at double precision NOT NULL,
    payload jsonb NOT NULL,
    result jsonb,
    UNIQUE (provider, setup_id, account, server)
)
"""
