# Automatic Data Repair Engine V1

The worker monitors `XAUUSD_l` on `LiteFinance-MT5-Live` using the quarantined `ea_market_probe` snapshot. It uses separate read-only PostgreSQL transactions for source data and writes evidence, gaps, audit summaries and heartbeat only to `data_repair_*` tables. A PostgreSQL advisory lock serializes worker cycles. PostgreSQL commits each job and its checkpoint together. Dry run is the only supported mode.

## Deploy

From the Amir AI Assistant checkout, with the existing `.env` and TimescaleDB volume:

```bash
git pull --ff-only origin main
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 180 market-api frontend data-repair-worker
docker compose ps data-repair-worker
docker compose logs --tail=50 data-repair-worker
curl -fsS http://127.0.0.1:8030/data-health/worker
curl -fsS 'http://127.0.0.1:8030/data-health/repairs?kind=pending&limit=25'
```

Open **Data Health** in the React terminal at `http://127.0.0.1:5175`. The worker creates its tables on startup and waits if the market API has not yet initialized the market schema. Leave `AMIR_UTC_COLLECTOR_ENABLED=0`. Use the existing Command EA probe with its collector token and broker configuration. The worker does not need the token or a Gemini key.

Optional `.env` intervals are `DATA_REPAIR_PROBE_SECONDS=60`, `DATA_REPAIR_GAP_SECONDS=300`, and `DATA_REPAIR_AUDIT_SECONDS=86400`. The recent scan covers seven days of stored candles. The full audit covers all stored history for the five supported timeframes. The first idle cycle runs all due jobs. Jobs are serialized, so a long audit can delay a poll. Restarting preserves the checkpoints. Stop monitoring with `docker compose stop data-repair-worker`; evidence remains in PostgreSQL.

## Read the evidence

- `/data-health` returns the last full audit totals, recent scan totals, current evidence counts and worker state.
- `/data-health/worker` returns heartbeat, dry-run status, latest probe receipt, and synchronization, gap scan and audit timestamps. A receipt over five minutes old is stale. Last synchronization means the worker processed a quarantined snapshot.
- `/data-health/gaps` lists historical gap observations. The missing count refers to grid slots between stored opens. Compare the last-seen timestamp with the latest scans for recency.
- `/data-health/repairs` lists quarantined comparisons and candidates. Use `kind=matches`, `kind=pending` or `kind=conflicts` for current filtered evidence. The unfiltered view includes superseded evidence.
- Both histories accept `limit` from 1 to 100 and an exclusive `before` cursor returned as `next_before`. Audit history is retained in `data_repair_audits`.

## Verification rules and limitations

- The reported sample had 1,283,305 stored candles, 480/480 matching M1/M5/M15/H1 comparisons and 120/120 matching broker-aligned H4 comparisons. The UI shows evidence captured by this worker and counts from its own audits.
- Conversion uses the historical importer's bounded +120-minute correction window, from 2026-10-29 inclusive through 2026-12-06 exclusive in encoded broker wall time. It also requires a reported +120-minute offset. This window comes from the existing importer and its evidence is sample-based. Summer, dates outside this window and other brokers require additional verification.
- Monday 01:06–23:59 and Tuesday–Friday 01:02–23:59 broker hours are used only to label possible closures inside the known-offset window. Historical weekly schedule changes and holidays remain unverified. Gaps record internal spacing between stored opens. The audit does not infer a first or last expected candle.
- A missing direct candle is a pending observation from MT5. A direct OHLC match against `historical_csv` verifies price agreement within the probe's existing 0.011 tolerance. Other source rows do not establish verified agreement.
- Historical H4 rows are UTC-aligned. The worker builds a separate, broker-aligned candidate from historical M1 and requires all 240 distinct minute opens and probe OHLC agreement for a verified H4 candidate. A partial M1 match is logged separately. H4 candidates are unsuitable for insertion into the existing UTC-aligned series.
- The EA replaces its latest snapshot and sends up to 120 closed candles per timeframe. A worker cannot recover missed snapshots, arbitrary older gaps, or reusable volume and spread from this OHLC-only probe. The worker does not generate candles for absent evidence. Evidence and audit history have no automatic retention policy in V1.

## Test

```bash
DJANGO_SETTINGS_MODULE=backend.settings python -m pytest -q
docker compose config --quiet
```

The opt-in integration test uses a **disposable, empty** TimescaleDB database configured through the standard `PG*` variables. It creates schema and data, installs a trigger that rejects market-table writes, then compares every fixture row before and after the worker runs.

```bash
DATA_REPAIR_TEST_POSTGRES=1 python -m pytest -q tests/test_data_repair_postgres.py
```
