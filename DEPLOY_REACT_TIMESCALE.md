# React + Django + TimescaleDB
Keep existing .env, data and artifacts. Set POSTGRES_PASSWORD in .env.
Run docker compose up -d --build. React: http://127.0.0.1:5175; Django: http://127.0.0.1:8030/health; Streamlit: http://127.0.0.1:8501.
After startup: docker compose exec market-api python -m assistant.migrate_sqlite_to_timescale --sqlite data/live.sqlite3
Never use down -v unless intentionally deleting database volumes. No automatic orders. Legacy Streamlit pages may still read SQLite. No validated live AI inference. Historical CSVs remain intact. This is a compact first implementation, not a verified pixel-perfect reproduction. Runtime and visual tests pending.
