# Local collector prototype
Install requirements-live.txt in Python 3.11/3.12. Set AMIR_COLLECTOR_TOKEN to a random secret in the terminal and run:
```bash
export AMIR_COLLECTOR_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
echo "$AMIR_COLLECTOR_TOKEN"
python -m uvicorn market_api:app --host 127.0.0.1 --port 8030
```
Copy mt5/AmirDataCollectorEA.mq5 into MT5 MQL5/Experts, compile in MetaEditor, allow WebRequest to http://127.0.0.1:8030 in Expert Advisors options, attach to the gold chart and enter the token locally. Never commit the token. Set the broker server UTC offset correctly before ingesting; the prototype uses a fixed offset and is not suitable for history spanning offset changes. Verify timestamps against UTC before training. WebRequest requires EA permissions but this source contains no order functions. Do not expose the API publicly. Run streamlit run app.py in another terminal. The Market Intelligence page reads local SQLite or a CSV. Initial history is bounded to 600 bars per timeframe by default. Gaps reset indicators; long windows may remain unavailable across market closures. Raw ticks, bid/ask snapshots, positions, full historical backfill and TensorFlow integration are not implemented yet. Runtime and MetaEditor compilation must be verified locally. Keep live.sqlite3 private and out of Git.
