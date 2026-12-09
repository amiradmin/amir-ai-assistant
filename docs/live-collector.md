# Local collector prototype
Install requirements-live.txt in Python 3.11/3.12. Set AMIR_COLLECTOR_TOKEN to a random secret in the terminal and run:
```bash
export AMIR_COLLECTOR_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
echo "$AMIR_COLLECTOR_TOKEN"
python -m uvicorn market_api:app --host 127.0.0.1 --port 8030
```
Copy mt5/AmirDataCollectorEA.mq5 into MT5 MQL5/Experts, compile in MetaEditor, allow WebRequest to http://127.0.0.1:8030 in Expert Advisors options, attach to the gold chart and enter the token locally. Never commit the token. Set the broker server UTC offset correctly before ingesting; the prototype uses a fixed offset and is not suitable for history spanning offset changes. Verify timestamps against UTC before training. WebRequest requires EA permissions but this source contains no order functions. Do not expose the API publicly. Run streamlit run app.py in another terminal. The Market Intelligence page reads local SQLite or a CSV. Initial history is bounded to 600 bars per timeframe by default. Gaps reset indicators; long windows may remain unavailable across market closures. Raw ticks, bid/ask snapshots, positions, full historical backfill and TensorFlow integration are not implemented yet. Runtime and MetaEditor compilation must be verified locally. Keep live.sqlite3 private and out of Git.

## Technical timeframe availability

The collector exports closed M1, M5, M15, H1, and H4 candles. EA v1.03 uses LiteFinance's published seasonal offset per candle when `ServerUtcOffsetMinutes=0`. It uses UTC+2 in winter and UTC+3 in summer, with changes on the last Sundays of March and October. Existing EA instances may retain their fixed setting when upgraded. Select 0 after loading the new version and use this mode only on the matching LiteFinance server. Reattaching the collector attempts to resend its available history. Verify WebRequest, the collector token, and `AMIR_UTC_COLLECTOR_ENABLED=1` on the API.

M15 and H1 need 50 consecutive trading candles. The engine allows empty candle slots that fall entirely outside LiteFinance's published XAUUSD schedule, including weekends. During US and European DST mismatch weeks it treats slots covered by either the standard or one-hour-earlier schedule as potentially open. Missing open-session candles and unscheduled or holiday gaps can still make reports provisional. H4 retains strict continuity. The calendar rule does not write or generate any candles.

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
