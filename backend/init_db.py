from assistant.timescale_store import connection,init_schema
if __name__=="__main__":
    with connection() as conn:
        init_schema(conn)
        conn.execute("CREATE TABLE IF NOT EXISTS sentiment_history(created_at TIMESTAMPTZ PRIMARY KEY,payload JSONB NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS sentiment_attempt(id INTEGER PRIMARY KEY,attempted_at TIMESTAMPTZ NOT NULL)")

        conn.execute("CREATE TABLE IF NOT EXISTS ea_snapshot(account TEXT NOT NULL,server TEXT NOT NULL,received_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL,PRIMARY KEY(account,server))")
