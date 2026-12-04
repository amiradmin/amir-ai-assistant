"""Strict OHLCV loader; no trading connectivity."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

REQUIRED = ("time", "open", "high", "low", "close")
PRICE = ("open", "high", "low", "close")


def load_candles(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    missing = set(REQUIRED) - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")
    if len(df) < 300:
        raise ValueError("At least 300 closed M15 candles required for exploratory training")
    parsed = pd.to_datetime(df["time"], errors="raise", utc=True)
    if parsed.isna().any():
        raise ValueError("Invalid timestamp")
    df = df.copy()
    df["time"] = parsed
    if not df["time"].is_monotonic_increasing or df["time"].duplicated().any():
        raise ValueError("Candles must be time-sorted and timestamps unique")
    if (df["time"].dt.minute % 15).any() or (df["time"].dt.second != 0).any():
        raise ValueError("Candles must align to M15 boundaries")
    for col in PRICE:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if df[list(PRICE)].isna().any().any():
        raise ValueError("Prices must be finite numbers")
    if not np.isfinite(df[list(PRICE)].to_numpy()).all():
        raise ValueError("Non-finite OHLC values")
    if (df[list(PRICE)] <= 0).any().any():
        raise ValueError("OHLC prices must be positive")
    if (df["high"] < df[["open", "close", "low"]].max(axis=1)).any():
        raise ValueError("High must be >= open, close and low")
    if (df["low"] > df[["open", "close", "high"]].min(axis=1)).any():
        raise ValueError("Low must be <= open, close and high")
    # Market closures/gaps can be genuine; do not silently interpolate them.
    return df.reset_index(drop=True)
