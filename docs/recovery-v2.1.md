# Recovery V2.1

## December 5 diagnosis

The prior verified +120-minute window ended at broker wall midnight on December 5, 2026, equal to **December 4 at 22:00 UTC**. The V2 planner had no approved offset covering the next open or its current UTC target, so it returned `offset_unverified` and null targets although MT5 was connected. The persisted cursors all stopped at exactly that boundary.

Read-only queries found that the M1 page `[21:58, 22:00)` UTC contained the 21:58 candle and one absent open at **21:59 UTC**. The native candle matched the historical CSV row at 21:58 (OHLC 3793.97 / 3794.57 / 3792.88 / 3794.57). The broker probe advertised Friday close at 23:59 broker wall time, so 21:59 UTC is the closing minute under the prior verified UTC+2 offset. The Saturday retry can classify that minute as a closure based on the dated native/archived candle pair and the broker schedule. The four higher-timeframe pages each contained a native original.

The running frontend image and repository both contained **Dashboard, Markets, Terminal, AI Signals, AI Intelligence, Trade Decision and Data Health**. The provenance of the four-tab screenshot could not be established. The new navigation wraps when space is limited.

## Live verification and closure coverage

- The EA sends the untranslated broker tick timestamp in milliseconds with bid and ask. The API independently checks the Ubuntu kernel's UTC synchronization status and UTC receipt time. At least two distinct, advancing ticks must agree within the freshness tolerance. Repeated, stale or implausible ticks cannot establish a live offset.
- A corroborated Friday close lets the interface show **Market closed** without asserting a current UTC offset. The scheduled reopening display is an estimate based on the last verified offset and the broker's observed trading-session schedule. A weekend closure beyond the verified Friday boundary can be used to bridge recovery only after fresh reopening ticks corroborate the same offset near the advertised reopening. A changed offset can be verified for new observations and the unknown historical boundary stays quarantined.
- For outages inside one broker-wall trading session, fresh equal-offset anchors before and after the interruption can bracket a gap of up to four hours. Missing slots inside that span still require native candles or verified closure evidence. Gaps without suitable anchors, offset changes, early or late reopening evidence, missing broker history, and unresolved sessions keep the gate closed.
- The API reports `MARKET_CLOSED`, `RECOVERING`, `OFFSET_UNVERIFIED`, `LIVE_READY`, or `OFFLINE`, with a separate blocking reason, clock evidence, per-timeframe cursors and recent unresolved intervals. A verified broker closure is excluded from missing counts. Broker H4 stays separate from the legacy UTC-aligned grid. All staged recovery remains dry-run.

## Downtime tracking

The existing data-repair worker records lifecycle heartbeats in PostgreSQL every ten seconds. Each worker run saves the Ubuntu boot ID, startup and last heartbeat, clean shutdown time when available, and estimated downtime from the previous observed end. A changed boot ID distinguishes a host restart from a same-boot service interruption. An unclean shutdown is inferred from the last heartbeat and can overstate actual downtime by the heartbeat interval. Same-boot evidence alone cannot reliably separate a Docker daemon restart from a worker crash. MT5 disconnect and transport gaps are shown separately.

Recovery persists outstanding ranges and independent M1/M5/M15/H1/H4 checkpoints. Repeated pages retain one copy of each original candle. Review the latest downtime and unresolved per-timeframe ranges in **Data Health → Startup recovery**. Decision output stays blocked while recovery or freshness checks fail.

## Deploy

Use the existing Compose project and database volume:

```bash
git pull --ff-only origin main
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 180 market-api frontend data-repair-worker
curl -fsS http://127.0.0.1:8030/data-health/recovery
```

Compile and reload the updated `mt5/AmirCommandEA.mq5` (version 4.10) on the existing `XAUUSD_l` chart. Keep recovery in dry-run and automated trading disabled. Existing Ubuntu login autostart can be reused. Verify Ubuntu clock sync with `timedatectl show -p NTPSynchronized`. Open the React frontend on port 5175. If an earlier tab still shows four sections, reload the page and check the URL and running frontend image. See [startup deployment](startup-recovery.md) for the existing Wine and Docker setup.
