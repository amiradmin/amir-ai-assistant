# Project plan

## Phase 1 — Reliable offline research (this commit)
- CSV loader with strict OHLC and timestamp verification
- Leak-aware, closed-bar feature extraction using only information available at each signal time
- Three-class one-hour direction labels with an explicit neutral threshold
- Time-ordered 60/20/20 division with an embargo between sets
- TensorFlow dense classifier, train-only normalization, L2, dropout, early stopping
- Majority-class baseline; validation and sealed test classification reports
- Minimal offline dashboard and tests

## Phase 2 — Evidence
- Add walk-forward evaluation, confidence calibration and uncertainty
- Compare with logistic regression and Random Forest on identical samples
- Broker-specific transaction-cost model and trade simulator separated from classification accuracy
- Preserve every experiment's configuration, hashes and source date ranges

## Phase 3 — Advisory UI
- Read-only live data adapter, strict freshness/data-gap checks and last-closed candle tracking
- Explainable direction/regime/risk view; explicit WAIT on unknown/stale data
- Human-managed position journal and exit alerts, never order placement

## Later research
- Entry and exit target definitions and labels without forward leakage
- Functional API, Wide & Deep, sequence models only after simple baselines
- Paper-only forward trial before considering any real-money decision support

**No auto execution or broker credentials at any stage.**
