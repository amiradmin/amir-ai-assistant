# Startup recovery and dynamic MT5 backfill

See [V2.1 closure, UTC and downtime handling](recovery-v2.1.md) for current behavior.

Recovery is dry-run only. Command EA requests native, closed MT5 candles through the authenticated loopback API. PostgreSQL stores the originals in `recovery_native_bars`, separately from `market_bars`, research files and model artifacts. The V1.1 collector probe and audit remain available. Neither recovery nor the decision gate calls Gemini.

## Deploy on Ubuntu

Run from the existing Amir AI Assistant checkout with its current `.env` and Compose project name.

```bash
git pull --ff-only origin main
sudo systemctl enable --now docker.service
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 180
docker compose ps
curl -fsS http://127.0.0.1:8030/data-health/recovery
```

The normal services have `restart: unless-stopped`. Once created and running, Docker restarts them when the daemon returns. Services intentionally stopped with Compose stay stopped, and a removed Compose project must be started again.

1. Open MT5's **File → Open Data Folder** and copy `mt5/AmirCommandEA.mq5` into that installation's `MQL5/Experts`. Compile it in MetaEditor. Reattach or reload the compiled EA on `XAUUSD_l` using the saved collector token, existing loopback WebRequest URL and verified current offset for legacy telemetry. Keep `EnableRecoveryDryRun=true`, automated trading off and `AMIR_UTC_COLLECTOR_ENABLED=0`. Keep the EA attached in the profile that MT5 restores on login.
2. Install or refresh the desktop login entry as the desktop user. The default installation is the existing `.mt5` Wine prefix. Supply the prefix and terminal path as arguments if yours differs.

   ```bash
   ./scripts/install-mt5-autostart.sh
   ```

   The entry uses the current account and chart settings from the existing MT5 configuration. A private, temporary configuration disables automated trading and DLL imports for the login-started session while permitting the telemetry EA. It uses MetaTrader's documented `/config` option and leaves the original settings and manual launcher intact. The installer does not launch the terminal. [MetaTrader startup configuration](https://www.metatrader5.com/en/terminal/help/start_advanced/start)
3. Open **Data Health → Startup recovery** at `http://127.0.0.1:5175`. Verify fresh contact, progress, closure and unresolved counts, last verified opens and last successful synchronization. The dashboard distinguishes host restart, transport interruption and MT5 disconnect. An interruption without a changed host boot ID cannot identify whether the network, Docker or EA was responsible.

## Reviewed boundaries

The built-in UTC offset covers the V1.1 sampled winter span. Compose also loads the bundled LiteFinance GMT+2 manifest from December 5, 2026 up to March 28, 2027 at broker midnight. For historical recovery beyond the bounded live verification described in V2.1, place a reviewed offset manifest under `data/raw` and set `RECOVERY_OFFSET_EVIDENCE=/repair-reference/<manifest>.json` in `.env`. Use `{"version":1,"broker":"LiteFinance-MT5-Live","symbol":"XAUUSD_l","periods":[...]}` with half-open `start_wall` and `end_wall` values (naive ISO strings), integer `offset_minutes`, `status:"verified"` and an `evidence` identifier for independent historical UTC observations. Unverified entries never authorize conversion. Overlapping UTC periods or ambiguous wall-time periods are rejected. A transition that interrupts a candle or changes a grid requires explicit evidence before its cursor can progress.

Set `DATA_REPAIR_SESSION_EVIDENCE=/repair-reference/<sessions>.json` only for independently verified historical intervals. The file format is described in the [data repair documentation](data-repair.md). A transport outage is recorded even during a broker closure. An empty response proves no closure by itself. Missing slots become verified closures only when the reviewed calendar covers the entire slot and recorded market evidence does not contradict it. A known active slot with no bar counts as missing. Unknown sessions and unavailable MT5 history remain unresolved and keep the decision gate closed.

## Recovery behavior and limits

- Each request is an exclusive-end range of at most 180 opens for one timeframe. MT5 calls `CopyRates` with the inclusive last instant of that requested range. History gaps or unavailable terminal data are recorded and retried after later ranges have been scanned. [MQL5 CopyRates reference](https://www.mql5.com/en/docs/series/copyrates)
- PostgreSQL persists the outstanding range, each timeframe's scan cursor and latest validated candle, page outcomes and conflicts. The same outstanding request survives client or server restart. Replayed responses cannot create extra candles or move another range's cursor. A scan cursor can advance past an unresolved page, but the analysis gate cannot.
- The initial scan starts after the last applicable independently verified record when one exists. If there is no verified anchor, the first-run lookback is limited to 72 hours and reviewed offset coverage. Subsequent outages can span longer; the practical limits are reviewed ranges and MT5 history availability, including the terminal's Max Bars setting.
- Data is attributed to the token-authenticated Command EA and scoped to the expected broker, symbol, exact requested page and reviewed offset. MT5 history is not a cryptographically signed broker feed. OHLC and native grids are validated; overlapping trusted canonical prices and complete staged M1 spans are checked where available. Disputed candles stay quarantined and require review. Broker-native H4 has its own grid label and is never read into legacy H4.
- The trade-decision endpoint returns WAIT without a candidate while recovery is incomplete, the heartbeat is stale or required closed bars are stale. A complete recovery can feed a temporary, read-only view into the existing research analysis. The existing quote freshness and 60 consecutive candle checks still apply, especially after a weekend. Analysis remains research-only and does not authorize entries or order execution.
- Docker health checks do not automatically reboot or replace a running but unhealthy container. Restart policies cover process exits and daemon restarts. The login launcher retries abnormal Wine exits with bounded backoff. It honors a clean manual close.

## Verification

Run the Python suite with `DJANGO_SETTINGS_MODULE=backend.settings python -m pytest -q`. Opt in to the integration tests only with a **disposable** PostgreSQL/TimescaleDB connection:

```bash
DATA_REPAIR_TEST_POSTGRES=1 python -m pytest -q tests/test_data_repair_postgres.py tests/test_recovery_postgres.py
```

The fixture replays 72 hours of native pages over a reviewed weekend, interrupts a page, replays a response, retries unavailable history and checks the decision gate. A trigger rejects all attempts to change the canonical market table. Separate tests simulate 90 minutes, three hours and 24 hours, unknown closures and offsets, and exclusive boundary validation.
