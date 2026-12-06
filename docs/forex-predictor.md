# Forex Predictor (experimental)

Separate CPU-only container, no broker credentials or order endpoints. Independent implementation inspired by https://github.com/Ilia-Abolhasani/forex-price-prediction (100 M1 bars, 30-bar horizon, $2 barriers, two LSTM layers). No upstream weights or dataset copied.

From repository root, ensure data/raw/XAUUSD_M1.csv contains verified UTC time,open,high,low,close columns and is sorted. Existing historical import expects this format. Do not use native broker timestamps without verified conversion.

    mkdir -p artifacts data/raw
    docker compose up -d --build forex-predictor frontend
    docker compose run --rm --no-deps forex-predictor python train.py --csv /input/XAUUSD_M1.csv --epochs 15
    docker compose ps
    curl -fsS http://127.0.0.1:5175/api/forex-predictor

Open http://127.0.0.1:5175 and select Forex Predictor. Training is explicit, CPU-bound, and must not run concurrently with another training job. The default uses the latest 120,000 CSV rows. The model and metadata persist under artifacts/forex_predictor; ensure that directory is writable by HOST_UID/HOST_GID. No model is included; the page initially displays MODEL_NOT_TRAINED. The service reads only the existing market API, and refuses stale, non-contiguous, unverified or in-sample live windows. The API port is not published to the host.

Raw chronological splits are 64/16/20 before generating windows; gaps and ambiguous intrabar first touches are excluded. Test accuracy and training-majority baseline are displayed. No trading-cost backtest or probability calibration is included; no trading validation or profit claims. Do not repeatedly tune using the held-out test results. Existing trade policies and database are unchanged.

Run lightweight tests: python -m pytest tests/test_forex_predictor.py -q
