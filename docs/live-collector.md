# Local collector prototype
## Docker dashboard and verified live feed
The React dashboard at `http://127.0.0.1:5175` polls `/api/account` every 10 seconds for
MT5 balance, equity and a fresh bid/ask quote, and `/api/market` every 15 seconds for
stored *closed* candles. A live quote is labeled separately from a candle close.

Run the Docker stack and attach both `AmirCommandEA` (telemetry and broker clock
verification) and the **updated** `AmirDataCollectorEA` (recent closed candles) to
`XAUUSD_l` in MT5. Compile each updated `.mq5` in MetaEditor, enter the same private
`AMIR_COLLECTOR_TOKEN` from `.env`, allow WebRequest to `http://127.0.0.1:8030`, and
set the actual broker UTC offset in each EA. Check the `Data Health` page for UTC
verification. The collector endpoint responds 503 while the clock is unverified,
stale or the offsets disagree; wait for advancing live ticks or correct the offset.
Only the most recent closed candle per timeframe is sent; old history is handled by
the separate recovery process. No historical collector toggle is required. The EA
does not place trades.

The dashboard cannot reach a user's laptop from this repository: run `docker compose
up -d --build market-api frontend` there after pulling these changes, and attach the
recompiled collector EA in the local MT5 terminal. Confirm with `/api/account`,
`/api/data-health/recovery` and the last closed candle time on the dashboard.

## Standalone prototype
Install requirements-live.txt in Python 3.11/3.12. Set AMIR_COLLECTOR_TOKEN to a random secret in the terminal and run:
```bash
export AMIR_COLLECTOR_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
echo "$AMIR_COLLECTOR_TOKEN"
python -m uvicorn market_api:app --host 127.0.0.1 --port 8030
```
Copy mt5/AmirDataCollectorEA.mq5 into MT5 MQL5/Experts, compile in MetaEditor, allow WebRequest to http://127.0.0.1:8030 in Expert Advisors options, attach to the gold chart and enter the token locally. Never commit the token. Set the broker server UTC offset correctly before ingesting; the prototype uses a fixed offset and is not suitable for history spanning offset changes. Verify timestamps against UTC before training. WebRequest requires EA permissions but this source contains no order functions. Do not expose the API publicly. Run streamlit run app.py in another terminal. The Market Intelligence page reads local SQLite or a CSV. Initial history is bounded to 600 bars per timeframe by default. Gaps reset indicators; long windows may remain unavailable across market closures. Raw ticks, bid/ask snapshots, positions, full historical backfill and TensorFlow integration are not implemented yet. Runtime and MetaEditor compilation must be verified locally. Keep live.sqlite3 private and out of Git.
