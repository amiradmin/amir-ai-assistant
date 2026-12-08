"""Freeze chronological boundaries inherited from prior research; count eligibility only."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
TRAIN_END = pd.Timestamp("2025-10-16T18:15:00Z")
HOLDOUT_START = pd.Timestamp("2026-05-14T10:00:00Z")

def main():
    m = json.loads((ROOT / "dataset_manifest.json").read_text())
    path = ROOT / m["file"]
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != m["sha256"]:
            raise ValueError("Snapshot hash mismatch")
    t = pd.to_datetime(pd.read_csv(path, usecols=["time"])["time"], utc=True)
    ns = t.to_numpy(dtype="datetime64[ns]").astype("int64")
    if len(t) != m["rows"] or np.any(np.diff(ns) <= 0):
        raise ValueError("Invalid timestamp order or count")
    starts = np.r_[0, np.flatnonzero(np.diff(ns) != 60_000_000_000)+1]
    ends = np.r_[starts[1:], len(t)]
    idx = np.arange(len(t))
    position = idx - np.repeat(starts, ends-starts) + 1
    remaining = np.repeat(ends, ends-starts) - idx - 1
    eligible = (position >= 50) & (remaining >= 5)
    if int(eligible.sum()) != m["audit"]["estimated_eligible"]:
        raise ValueError("Eligibility mismatch")
    # Last target candle must also precede the next partition.
    target_end = pd.to_datetime(ns + 300_000_000_000, utc=True, unit="ns")
    train = eligible & (t < TRAIN_END) & (target_end < TRAIN_END)
    validation = eligible & (t >= TRAIN_END) & (t < HOLDOUT_START) & (target_end < HOLDOUT_START)
    holdout = eligible & (t >= HOLDOUT_START)
    counts = {k:int(v.sum()) for k,v in [("train",train),("validation",validation),("holdout_sealed",holdout)]}
    print(json.dumps({"train_end_exclusive":str(TRAIN_END),"holdout_start":str(HOLDOUT_START),"counts":counts,"purged":int(eligible.sum())-sum(counts.values()),"holdout_prices_read":False,"model_fitted":False},indent=2))

if __name__ == "__main__":
    main()
