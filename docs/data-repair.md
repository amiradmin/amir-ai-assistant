# Automatic Data Repair Engine V1.1

The dry-run worker monitors `XAUUSD_l` on `LiteFinance-MT5-Live`. It reads `market_bars` and the quarantined `ea_market_probe` in read-only transactions. It writes only the `data_repair_*` PostgreSQL tables. Probe polling defaults to 60 seconds, recent gap scans to five minutes, and full audits to 24 hours. An advisory lock serializes worker jobs.

## Deploy

Use the existing Amir AI Assistant checkout, `.env` and TimescaleDB volume.

```bash
git pull --ff-only origin main
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 180 market-api frontend data-repair-worker
docker compose ps data-repair-worker
curl -fsS http://127.0.0.1:8030/data-health/worker
curl -fsS 'http://127.0.0.1:8030/data-health/repairs?kind=rejected&limit=25'
```

Open **Data Health** at `http://127.0.0.1:5175`. Leave `AMIR_UTC_COLLECTOR_ENABLED=0`. The worker upgrades its own metadata and schedules a fresh audit and probe check. It evaluates a fresh quarantine snapshot when available. It retains prior evidence as history and supersedes it when the same candle is re-evaluated. No CSV or market dataset is rewritten.

Compose mounts `data/raw` read-only under `/repair-reference`. The default `DATA_REPAIR_NATIVE_ARCHIVE` is `/repair-reference/total_XAUUSD_l_M1_202402070358_202612042358.csv`. The worker trusts the captured native archive only if the exact bytes match its pinned SHA-256. A missing or mismatched file leaves corrected references unverified and is visible in worker status. A new archive needs separate provenance review before it can become a reference.

`DATA_REPAIR_SESSION_EVIDENCE` is optional and points to a separately reviewed JSON file in the read-only mount. Its format is `{"version":1,"broker":"LiteFinance-MT5-Live","symbol":"XAUUSD_l","intervals":[...]}`. Each reviewed interval supplies `start_utc`, `end_utc`, `state` (`active` or `closed`), `status` (`verified`) and a nonempty `evidence` identifier. Use UTC minute-aligned, nonoverlapping, half-open intervals. Never populate them by copying the current weekly schedule. Unrecognized or missing interval coverage does not reduce a coverage denominator.

## Reference and coverage rules

- The original importer inserted `ea_corrected_utc` first. The historical CSV inserts then skipped keys already occupied by those rows. The V1 source filter therefore could not see CSV rows at those keys.
- V1.1 independently reconstructs corrected references from the preserved native archive. The quarantined probe, the corrected row, and its pre-correction EA snapshot cannot serve as verification inputs. For a corrected price match, all three OHLC comparisons must agree within the existing tolerance. A partial independent archive match is visible but does not approve the reference.
- M5, M15, H1 and H4 report wall-clock M1 coverage and session coverage separately. Present trusted M1 or native archived M1 is evidence of activity. Only reviewed closures are excluded. Session coverage is indeterminate when missing intervals are unclassified, only possible closures, or conflict with observed candles. A higher-timeframe price match does not establish missing-minute coverage.
- Gap counts are grid opens strictly between the two recorded adjacent opens. The next observed open is excluded. On irregular boundaries the first strictly subsequent grid open starts the gap. Slot classifications distinguish verified scheduled closures, missing active sessions, possible scheduled closures, unknown sessions and unknown offsets. Mixed ranges give a breakdown. The audit does not infer a gap before or after stored history.
- Broker H4 probe boundaries are validated against native broker-wall multiples of four hours and separately from the legacy UTC-aligned H4 storage grid. The H4 reconstruction uses only real trusted M1 at those broker-aligned opens. Candidates remain in repair evidence and are unsuitable for insertion into the legacy UTC H4 series.

## Read-only replay of the December 5 snapshot

The captured data verifies 468 of 480 corrected references. M1 and M5 verify 120 each, M15 verifies 118 and H1 verifies 110. Twelve match the probe but have incomplete independent M1. Both H4 exceptions become verified candidates with archive-verified corrected M1. The other 41 partial H4 matches still lack sufficient session evidence. All times in the table are on December 4, 2026.

| Broker open | UTC open | Native OHLC | CSV-only reconstruction | Missing CSV M1 in UTC | Reconstruction with verified corrected M1 |
| --- | --- | --- | --- | --- | --- |
| 12:00 | 10:00 | 3640.45 / 3715.04 / 3630.90 / 3707.96 | 3640.45 / 3658.22 / 3635.65 / 3654.78 | [11:58, 14:00), 122 active minutes | 3640.45 / 3715.04 / 3630.90 / 3707.96, 240/240 |
| 16:00 | 14:00 | 3708.01 / 3773.21 / 3706.19 / 3763.45 | No M1 rows | [14:00, 18:00), 240 active minutes | 3708.01 / 3773.21 / 3706.19 / 3763.45, 240/240 |

The historical replay counted 629,711 intervening grid slots, the same total as V1 for this dataset. The narrower reviewed offset window leaves 3,730 ranges classified entirely as unknown historical offset, compared with 3,700 unknown-offset ranges in V1. There are also 42 possible closure ranges, 42 mixed ranges and 22 unknown historical session ranges. These counts do not verify closures.

## DST sample review

```bash
python -m assistant.data_repair.dst_verification   data/raw/total_XAUUSD_l_M1_202402070358_202612042358.csv
```

The pinned archive contains native wall-clock winter and summer observations and both spring and autumn transition samples. The last observed wall-clock bar moved from 23:58 to 22:58 between March 6 and 9 and back between March 27 and 30. It moved from 23:58 to 22:58 between October 23 and 26 and back between October 30 and November 2. January 5 and July 6 both show 01:06–23:58. First and last observed candles are neither UTC anchors nor proof of a historical session schedule.

Historical UTC anchors from the same feed were unavailable for these periods. The registry restricts conversion to the prior sampled winter UTC+2 comparison span. Summer and exact transition offsets remain unverified. If independently timestamped native bars become available, rerun with `--anchors path.csv`. The anchor CSV columns are `broker,symbol,native_wall,independent_utc,open,high,low,close,evidence`. Supply a naive native wall timestamp and a timezone-aware UTC timestamp authenticated from a separate capture, rather than a UTC timestamp produced by applying the offset under test. The tool checks exact native OHLC correspondence and reports candidate offsets at anchor times. It never approves or expands a registry period. Reviewed registry changes require a new version.

## API and tests

`GET /data-health` shows worker, registry, reference and audit summaries. `GET /data-health/worker` includes the dry-run flag, archive status and heartbeat. Gap and repair histories accept `limit` (1–100) and the returned exclusive `before` cursor. Repair history supports `kind=matches`, `pending`, `conflicts` or `rejected`. Audit history is retained in PostgreSQL. Quarantine retains only the latest probe and has no historical recovery capability.

```bash
DJANGO_SETTINGS_MODULE=backend.settings python -m pytest -q
docker compose config --quiet
# PG* must point at a disposable, empty TimescaleDB for this opt-in test.
DATA_REPAIR_TEST_POSTGRES=1 python -m pytest -q tests/test_data_repair_postgres.py
```

The integration test exercises the V1 metadata upgrade, uses a trigger that rejects writes to `market_bars`, and compares fixture rows before and after the worker runs.
