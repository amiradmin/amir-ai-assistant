# React + Django + TimescaleDB
Keep existing .env, data and artifacts. Set POSTGRES_PASSWORD in .env.
Run docker compose up -d --build. React: http://127.0.0.1:5175; Django: http://127.0.0.1:8030/health; Streamlit: http://127.0.0.1:8501.
After startup: docker compose exec market-api python -m assistant.migrate_sqlite_to_timescale --sqlite data/live.sqlite3
Never use down -v unless intentionally deleting database volumes. No automatic orders. Legacy Streamlit pages may still read SQLite. No validated live AI inference. Historical CSVs remain intact. This is a compact first implementation, not a verified pixel-perfect reproduction. Runtime and visual tests pending.

## Manual setup monitor

The `manual-setup-worker` service reads stored Gemini, Groq and Cloudflare reports, closed M15/H1
candles, broker telemetry and the broker probe. It monitors setups from saved reports without requesting new AI analysis. The market API initializer creates `manual_trade_setup` and
`manual_trade_monitor` on startup. The setup worker starts after the API is healthy.

Set `MANUAL_SETUP_EXTRA_COST` in the deployment environment to your estimated
round-trip commission and slippage for XAUUSD, expressed in quote-price units.
The worker includes a separate spread allowance. An unset estimate blocks entry
confirmation. An explicit zero represents zero estimated extra cost. The default
minimum reward/risk to TP1 is 1.5, evaluated at the least favorable entry-zone
edge. A report expires after 5,400 seconds by default. Configure overrides with
`MANUAL_SETUP_MIN_RR`, `MANUAL_SETUP_TTL_SECONDS`, `MANUAL_SETUP_RETEST_ATR`,
`MANUAL_SETUP_ENTRY_ATR`, `MANUAL_SETUP_STOP_ATR` and
`MANUAL_SETUP_MAX_SPREAD_ATR`. Settings are frozen per setup.

M15 and H1 need 50 verified closed bars each and a fresh, strict assessment from the selected provider. H4 is optional. Price and sizing require one connected broker
account and a recent broker probe matching its server, symbol and currency.
Sizing uses the broker's quoted account units directly, including cents on cent
accounts, and requires a balance entered in those same units. The dashboard can
show each provider’s bias while actionable monitoring remains blocked.

The history page reports quote levels observed for up to 24 hours after
confirmation. Observations sample the stored telemetry and can miss price moves
between snapshots. They imply neither a fill nor realized performance. Browser
alerts depend on browser permission and an open dashboard.

After the commit is available on origin/main, from the assistant checkout run:

```bash
git switch main
git pull --ff-only origin main
docker compose up -d --build market-api manual-setup-worker frontend
docker compose ps market-api manual-setup-worker frontend
```

Groq and Cloudflare use the same manual state machine with independent reports,
setup histories, browser alert preferences, and chart overlays. The initializer
assigns existing setup history to Gemini. The read-only setup endpoints accept
`?provider=gemini`, `?provider=groq`, or `?provider=cloudflare`, with Gemini as
the default.
