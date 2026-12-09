"""Experiment 001: fixed validation comparison, no holdout price processing."""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import tensorflow as tf
import os
from feature_engineering import build_segment
from split_audit import TRAIN_END, HOLDOUT_START

ROOT = Path(__file__).resolve().parent
COLS = ["ema_2", "ema_5", "ema_10"]

def main():
    m = json.loads((ROOT / "dataset_manifest.json").read_text())
    path = ROOT / m["file"]
    with path.open("rb") as f:
        digest = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
        if digest.hexdigest() != m["sha256"]:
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
    if not tf.config.list_physical_devices("GPU"):
        raise RuntimeError("GPU required")
    tf.config.set_soft_device_placement(False)
    x = train[COLS].to_numpy(dtype=np.float64)
    target = train.target.to_numpy(dtype=np.float64)
    # Center and scale using training only; QR avoids squaring condition number.
    mu, scale = x.mean(axis=0), x.std(axis=0)
    if np.any(scale <= 0):
        raise ValueError("Constant feature")
    ym = target.mean()
    design = (x - mu) / scale
    with tf.device("/GPU:0"):
        a = tf.constant(design, dtype=tf.float64)
        b = tf.constant((target - ym)[:, None], dtype=tf.float64)
        q, r = tf.linalg.qr(a, full_matrices=False)
        w = tf.linalg.triangular_solve(r, tf.matmul(q, b, transpose_a=True), lower=False)
        if "GPU:0" not in w.device:
            raise RuntimeError("GPU solve not verified")
        weights = w.numpy().ravel()
        pred = (tf.matmul(tf.constant((val[COLS].to_numpy() - mu) / scale), w) + ym).numpy().ravel()
    reference = np.linalg.lstsq(design, target - ym, rcond=None)[0]
    np.testing.assert_allclose(weights, reference, rtol=1e-6, atol=1e-7)
    coef = weights / scale
    intercept = ym - mu @ coef
    if not np.isfinite(pred).all():
        raise ValueError("Nonfinite predictions")
    y = val.target.to_numpy()
    base = val.baseline.to_numpy()
    def metrics(p):
        return {"rmse": float(np.sqrt(np.mean((y-p)**2))),
                "mae": float(np.mean(np.abs(y-p))),
                "r2": float(1-np.sum((y-p)**2)/np.sum((y-y.mean())**2)),
                "directional_accuracy": float(np.mean(np.sign(p-base)==np.sign(y-base)))}
    b, l = metrics(base), metrics(pred)
    print(json.dumps({"experiment":"001-gpu","tensorflow":tf.__version__,"device":w.device,"cpu_reference_verified":True,"code_revision":os.environ.get("RESEARCH_COMMIT","unknown"),"dataset_sha256":m["sha256"],
        "train_rows":len(train),"validation_rows":len(val),
        "baseline":b,"linear_regression":l,
        "rmse_improvement_percent":100*(1-l["rmse"]/b["rmse"]),
        "coefficients":dict(zip(COLS,coef.tolist())),
        "intercept":float(intercept),
        "mode":"VALIDATION_ONLY","holdout_evaluated":False,
        "limitations":["Historical UTC offset not fully verified","Fixed validation comparison only; walk-forward pending","No trading costs or profitability evaluation"]},indent=2))

if __name__ == "__main__":
    main()
