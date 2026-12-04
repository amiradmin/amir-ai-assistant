"""Causal closed-candle features and fixed-horizon classification labels."""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZON = 4
LOOKBACK = 20
FEATURES = ("return_1", "return_4", "range_pct", "body_pct", "ema_dist", "volatility_12", "rsi_14", "atr_pct")


def make_examples(candles: pd.DataFrame, *, horizon: int = HORIZON, neutral_return: float = 0.0015) -> pd.DataFrame:
    if horizon < 1 or not 0 < neutral_return < 1:
        raise ValueError("Invalid label configuration")
    d = candles.copy()
    close = d["close"]
    d["return_1"] = close.pct_change()
    d["return_4"] = close.pct_change(4)
    d["range_pct"] = (d["high"] - d["low"]) / close
    d["body_pct"] = (d["close"] - d["open"]) / close
    ema = close.ewm(span=20, adjust=False).mean()
    d["ema_dist"] = (close - ema) / close
    d["volatility_12"] = d["return_1"].rolling(12).std()
    delta = close.diff()
    gains = delta.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    losses = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    rs = gains / losses.replace(0, np.nan)
    d["rsi_14"] = (100 - 100 / (1 + rs)).fillna(50) / 100
    true_range = pd.concat([(d["high"] - d["low"]),
                            (d["high"] - close.shift()).abs(),
                            (d["low"] - close.shift()).abs()], axis=1).max(axis=1)
    d["atr_pct"] = true_range.ewm(alpha=1/14, adjust=False, min_periods=14).mean() / close
    future = close.shift(-horizon) / close - 1
    d["target"] = np.where(future > neutral_return, 2, np.where(future < -neutral_return, 0, 1))
    # Never label the last horizon bars as flat, since their future is unknown.
    d.loc[d.index[-horizon:], "target"] = np.nan

    # Only use examples where all lagged indicators and future targets are
    # uninterrupted: do not infer price movement across missing M15 candles.
    time = pd.to_datetime(d["time"], utc=True)
    cadence = time.diff().eq(pd.Timedelta(minutes=15))
    past_ok = cadence.rolling(LOOKBACK, min_periods=LOOKBACK).sum().eq(LOOKBACK)
    next_ok = pd.Series(True, index=d.index)
    for lag in range(1, horizon + 1):
        next_ok &= time.shift(-lag).sub(time).eq(pd.Timedelta(minutes=15 * lag))
    d = d.loc[past_ok & next_ok, ["time", *FEATURES, "target"]].dropna()
    d["target"] = d["target"].astype(int)
    return d.reset_index(drop=True)
