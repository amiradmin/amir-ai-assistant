# Amir AI Trading Assistant

A **manual, research-first** XAUUSD decision-support application built independently from Ramon. Local read-only MT5 candle collector; no broker credentials or order execution.

## Initial scope
- Symbol: XAUUSD (historical OHLCV CSV)
- Bar interval: M15
- Prediction target: **up / down / flat** over the next four closed M15 bars (one hour)
- Simple TensorFlow/Keras classifier compared with a majority-class baseline
- Strict chronological train/validation/test splits with a four-bar embargo to reduce label overlap
- Offline Streamlit dashboard for exploring data and saved evaluation reports
- No signals advertised as profitable until independently validated, with costs and realistic execution

## Docker quick start (recommended)

See [Docker setup](docs/docker.md) for initialization, persistent data, tests and on-demand training. The API and dashboard bind to localhost only. See [startup and MT5 recovery](docs/startup-recovery.md) for automatic login startup, dry-run backfill and decision readiness.

## Optional native Python setup (Ubuntu, Python 3.11 or 3.12)
```bash
git clone https://github.com/amiradmin/amir-ai-assistant.git
cd amir-ai-assistant
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
streamlit run app.py
```

Training requires an actual historical CSV (no fabricated data). Import data into `data/raw/` (ignored by Git). Required columns: `time,open,high,low,close`; optional `volume`, `spread`.

```bash
python -m assistant.train --csv data/raw/XAUUSD_M15.csv --out artifacts/direction-v1
```

The training command creates a model, feature normalization embedded in the model, and a JSON report. It may refuse small or invalid datasets rather than produce misleading scores. `artifacts/` is gitignored.

### CSV requirements
- Chronologically timestamped fully **closed** M15 bars, UTC or with an explicit timezone; naive timestamps are interpreted as UTC
- One unambiguous price stream and consistent broker symbol
- Exactly one bar per timestamp, no duplicates, and complete 15-minute cadence within retained segments
- Prices must be positive, with valid OHLC bounds. Spread, if included, is metadata in **points** and not automatically subtracted from classification metrics
- Train, validation and test are chronological, not shuffled across time
- Model training measures forecast quality, **not** tradable net P&L

## Design boundaries
1. Entire project independent from Ramon. No legacy strategy workers, EA commands or risk configuration.
2. Offline training and a local read-only MT5 candle ingestion prototype. No automatic orders.
3. No future-derived feature leakage. Feature statistics and normalizer are fitted on train only.
4. Holdout test results are descriptive; use repeated forward tests before any claims of profitability.
5. The predictor uses only closed candles. During real-world use, no prediction is a trade instruction.

See [docs/architecture.md](docs/architecture.md) for milestones.
