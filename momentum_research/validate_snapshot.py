"""Audit frozen snapshot and count causal feature eligibility; no model fitting."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent

def main():
    manifest = json.loads((ROOT / "dataset_manifest.json").read_text())
    path = ROOT / manifest["file"]
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != manifest["sha256"]:
        raise ValueError("Snapshot hash mismatch")
    df = pd.read_csv(path, parse_dates=["time"])
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="raise")
    if len(df) != manifest["rows"] or not df.time.is_monotonic_increasing or df.time.duplicated().any():
        raise ValueError("Invalid row count or timestamp order")
    if not df.symbol.eq(manifest["symbol"]).all() or not df.timeframe.eq(manifest["timeframe"]).all():
        raise ValueError("Unexpected symbol/timeframe")
    if df.time.isna().any() or not df.time.eq(df.time.dt.floor("min")).all():
        raise ValueError("Invalid timestamp grid")
    if df.time.iloc[0] != pd.Timestamp(manifest["first_open"]) or df.time.iloc[-1] != pd.Timestamp(manifest["last_open"]):
        raise ValueError("Unexpected time boundaries")
    prices = df[["open", "high", "low", "close"]]
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any() or (df.high < prices.max(axis=1)).any() or (df.low > prices.min(axis=1)).any():
        raise ValueError("Invalid OHLC")
    ns = df.time.to_numpy(dtype="datetime64[ns]").astype("int64")
    segment = np.r_[True, np.diff(ns) != 60_000_000_000].cumsum()
    group = df.groupby(segment, sort=False)
    position = group.cumcount() + 1
    remaining = group.time.transform("size") - position
    eligible = (position >= manifest["warmup_bars"]) & (remaining >= manifest["horizon_bars"])
    print(json.dumps({"sha256": digest, "rows": len(df), "segments": int(np.unique(segment).size), "eligible": int(eligible.sum()), "excluded": int((~eligible).sum()), "status": "HOLDOUT_BOUNDARIES_PENDING", "model_fitted": False}, indent=2))
    if int(eligible.sum()) != manifest["audit"]["estimated_eligible"]:
        raise ValueError("Eligibility differs from audit")

if __name__ == "__main__":
    main()
