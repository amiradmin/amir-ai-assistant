"""Experiment 001: fixed validation comparison, no holdout price processing."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from feature_engineering import build_segment
from split_audit import TRAIN_END, HOLDOUT_START

ROOT = Path(__file__).resolve().parent
COLS = ["ema_2", "ema_5", "ema_10"]

def main():
    m = json.loads((ROOT / "dataset_manifest.json").read_text())
    path = ROOT / m["file"]
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != m["sha256"]:
            raise ValueError("Snapshot hash mismatch")
    # Read only the chronological prefix before holdout, including no holdout labels.
    times = pd.to_datetime(pd.read_csv(path, usecols=["time"])["time"], utc=True)
    n = int((times < HOLDOUT_START).sum())
    df = pd.read_csv(path, usecols=["time", "close"], nrows=n)
    df["time"] = pd.to_datetime(df.time, utc=True)
    if not (df.time < HOLDOUT_START).all():
        raise ValueError("Holdout boundary violated")
    ns = df.time.to_numpy(dtype="datetime64[ns]").astype("int64")
    segments = np.r_[True, np.diff(ns) != 60_000_000_000].cumsum()
    parts = [build_segment(g.close) for _, g in df.groupby(segments, sort=False)]
    features = pd.concat(parts)
    t = df.time.loc[features.index]
    end = pd.to_datetime(t.to_numpy(dtype="datetime64[ns]").astype("int64") + 300_000_000_000, unit="ns", utc=True)
    train = features.loc[(t < TRAIN_END).to_numpy() & (end < TRAIN_END)]
    val = features.loc[(t >= TRAIN_END).to_numpy() & (end < HOLDOUT_START)]
    if (len(train), len(val)) != (574735, 192326):
        raise ValueError(f"Unexpected split counts: {len(train)}, {len(val)}")
    model = LinearRegression().fit(train[COLS], train.target)
    y = val.target.to_numpy()
    base = val.baseline.to_numpy()
    pred = model.predict(val[COLS])
    def metrics(p):
        return {"rmse": float(np.sqrt(mean_squared_error(y,p))),
                "mae": float(mean_absolute_error(y,p)),
                "r2": float(r2_score(y,p)),
                "directional_accuracy": float(np.mean(np.sign(p-base)==np.sign(y-base)))}
    b, l = metrics(base), metrics(pred)
    print(json.dumps({"experiment":"001","dataset_sha256":m["sha256"],
        "train_rows":len(train),"validation_rows":len(val),
        "baseline":b,"linear_regression":l,
        "rmse_improvement_percent":100*(1-l["rmse"]/b["rmse"]),
        "coefficients":dict(zip(COLS,model.coef_.tolist())),
        "intercept":float(model.intercept_),
        "mode":"VALIDATION_ONLY","holdout_evaluated":False,
        "limitations":["Historical UTC offset not fully verified","Fixed validation comparison only; walk-forward pending","No trading costs or profitability evaluation"]},indent=2))

if __name__ == "__main__":
    main()
