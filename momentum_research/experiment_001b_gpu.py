"""Experiment 001B: expanding-window validation within original training period."""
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

def evaluate(train, val):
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

    actual = np.sign(y-base)
    return {"train_rows":len(train),"validation_rows":len(val),"baseline":b,
            "linear_regression":l,"rmse_improvement_percent":100*(1-l["rmse"]/b["rmse"]),
            "direction_class_fractions":{str(k):float(np.mean(actual==k)) for k in (-1,0,1)},
            "train_majority_direction_accuracy":float(np.mean(actual==np.bincount((np.sign(train.target.to_numpy()-train.baseline.to_numpy())+1).astype(int),minlength=3).argmax()-1)),
            "device":w.device,"cpu_reference_verified":True}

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
    n = int((times < TRAIN_END).sum())
    df = pd.read_csv(path, usecols=["time", "close"], nrows=n)
    df["time"] = pd.to_datetime(df.time, utc=True)
    if not (df.time < TRAIN_END).all():
        raise ValueError("Holdout boundary violated")
    ns = df.time.to_numpy(dtype="datetime64[ns]").astype("int64")
    segments = np.r_[True, np.diff(ns) != 60_000_000_000].cumsum()
    parts = [build_segment(g.close) for _, g in df.groupby(segments, sort=False)]
    features = pd.concat(parts)
    t = df.time.loc[features.index]
    end = pd.to_datetime(t.to_numpy(dtype="datetime64[ns]").astype("int64") + 300_000_000_000, unit="ns", utc=True)

    if not tf.config.list_physical_devices("GPU"):
        raise RuntimeError("GPU required")
    tf.config.set_soft_device_placement(False)
    eligible = (end < TRAIN_END)
    features = features.loc[eligible]
    t = t.loc[features.index]
    end = end[eligible]
    if len(features) != 574735:
        raise ValueError(f"Unexpected development count: {len(features)}")
    # First half for initial training; four equal-count chronological validation blocks.
    edges = np.linspace(len(features)//2,len(features),5,dtype=int)
    results = []
    for i in range(4):
        lo, hi = int(edges[i]), int(edges[i+1])
        start = t.iloc[lo]
        train = features.iloc[:lo].loc[end[:lo] < start]
        val = features.iloc[lo:hi]
        if i < 3:
            val = val.loc[end[lo:hi] < t.iloc[hi]]
        if train.empty or val.empty:
            raise ValueError("Empty fold")
        result = evaluate(train,val)
        result.update({"fold":i+1,"train_first":str(t.loc[train.index[0]]),
                       "train_last":str(t.loc[train.index[-1]]),
                       "validation_first":str(t.loc[val.index[0]]),
                       "validation_last":str(t.loc[val.index[-1]])})
        results.append(result)
    print(json.dumps({"experiment":"001B-gpu","tensorflow":tf.__version__,
        "code_revision":os.environ.get("RESEARCH_COMMIT","unknown"),
        "dataset_sha256":m["sha256"],"folds":results,
        "folds_beating_persistence":sum(r["rmse_improvement_percent"]>0 for r in results),
        "pooled_rmse":{k:float(np.sqrt(sum(r["validation_rows"]*r[k]["rmse"]**2 for r in results)/sum(r["validation_rows"] for r in results))) for k in ("baseline","linear_regression")},
        "fixed_validation_evaluated":False,"holdout_evaluated":False,
        "limitations":["Historical UTC offset not fully verified","Overlapping targets; observations not independent","No trading costs or profitability evaluation"]},indent=2))

if __name__ == "__main__":
    main()
