# Local collector prototype
Install requirements-live.txt in Python 3.11/3.12. Set AMIR_COLLECTOR_TOKEN to a random secret in the terminal and run:
```bash
export AMIR_COLLECTOR_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
echo "$AMIR_COLLECTOR_TOKEN"
python -m uvicorn market_api:app --host 127.0.0.1 --port 8030
```
Copy mt5/AmirDataCollectorEA.mq5 into MT5 MQL5/Experts, compile in MetaEditor, allow WebRequest to http://127.0.0.1:8030 in Expert Advisors options, attach to the gold chart and enter the token locally. Never commit the token. Set the broker server UTC offset correctly before ingesting; the prototype uses a fixed offset and is not suitable for history spanning offset changes. Verify timestamps against UTC before training. WebRequest requires EA permissions but this source contains no order functions. Do not expose the API publicly. Run streamlit run app.py in another terminal. The Market Intelligence page reads local SQLite or a CSV. Initial history is bounded to 600 bars per timeframe by default. Gaps reset indicators; long windows may remain unavailable across market closures. Raw ticks, bid/ask snapshots, positions, full historical backfill and TensorFlow integration are not implemented yet. Runtime and MetaEditor compilation must be verified locally. Keep live.sqlite3 private and out of Git.

## Technical timeframe availability

The collector exports closed M1, M5, M15, H1, and H4 candles (EA v1.02). After compiling and attaching a new version, it attempts to upload up to `HistoryBars` closed bars for each timeframe. Confirm WebRequest is allowed, the collector token matches the server, the configured broker UTC offset is correct for the requested period, and `AMIR_UTC_COLLECTOR_ENABLED=1` is active in the API container. Do not copy a fixed current offset over history spanning a DST change without verifying timestamps.

The AI technical engine requires 50 consecutive closed candles *per timeframe*. A score derived by compressing observed gaps is marked provisional and excluded from consensus. In particular, H4 spans market closures before it can accumulate 50 uninterrupted bars; H4 may remain provisional until the broker trading calendar is verified and the continuity rule can account for documented closures. Never insert synthetic candles or change the strict rule simply to make the gauge show a score.

Inspect the saved report (the refresh button does not generate a new report):

```bash
curl -fsS http://localhost:5175/api/gemini/skills |
  jq '{created_at, timeframes, technical: (.evidence.technical |
    with_entries(.value |= {status, contiguous_bars, gap_counts_seconds}))}'
```

Check recent stored bar times and spacings for H1 and H4:

```bash
for frame in H1 H4; do
  curl -fsS "http://localhost:5175/api/market?symbol=XAUUSD_l&timeframe=$frame&limit=100" |
    jq -r --arg frame "$frame" '.bars | (.[0:-1]) as $a | (.[1:]) as $b |
      range(0; $a | length) | select(($b[.].time - $a[.].time) !=
      (if $frame == "H1" then 3600 else 14400 end)) |
      [$a[.].time, $b[.].time, ($b[.].time - $a[.].time)] | @tsv'
done
```

For missing recent bars, compare the same intervals with the MT5 chart history. Restarting the EA sends its available history again; bars absent from the broker history must be investigated at the data source. Generate fresh reports from at least two providers after verifying the stored bars. A weekend closure is a different case from a missing bar during an open session.
