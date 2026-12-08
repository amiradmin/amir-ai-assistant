# Gold Momentum V1 — research protocol

Status: Step 1 defined; data audit pending. Research only, no live orders or production changes.

## Problem
Predict the arithmetic mean of the next five closed M1 close prices for XAUUSD_l, using information available at the close of bar t. This is a price proxy, not the spot/futures basis used in the course. Target: mean(close[t+1:t+6]). Initial inputs: EMA of close with spans 2, 5, 10 (adjust=False), computed causally within contiguous segments. Baseline: current close. First challenger: ordinary linear regression. Secondary return-target experiment requires a separately recorded revision.

## Data and evaluation
Audit source, symbol, UTC timestamp semantics, duplicates, OHLC validity, missing bars, session boundaries, and available spread/contract metadata before training. Never fabricate bars. Exclude targets crossing gaps and require adequate EMA warmup. Use chronological development/validation and a sealed final holdout; proposed 60/20/20 split subject to existing holdout constraints. Record exact boundaries and data hash before fitting; do not reopen previously sealed holdout for tuning. Purge training labels overlapping validation/test boundaries (five bars for this target). Fit preprocessing on training only. Use walk-forward validation within development. Compare RMSE, MAE and directional performance against persistence; report fold-level results. Later compare SVR, gradient boosting, and ensemble only under the same evaluation protocol. Record all trials, including failures.

## Trading evaluation (later)
Freeze decision rules before final test. Use next executable quote/bar, realistic bid/ask, spread, commission, slippage, contract size and volume limits. Report net PnL, monthly distribution, drawdown, trade count and cost sensitivity. No profitability claim based on price RMSE or validation alone. No live orders, production settings changes, or deployment authorized by this protocol.

## Gate
Step 2: read-only data audit and manifest. No training until audit and split boundaries are verified. Record code revision, dataset hash and configuration for every experiment.
