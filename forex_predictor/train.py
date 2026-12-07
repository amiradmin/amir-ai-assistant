"""Explicit offline training on a verified UTC CSV, never on live orders."""
import argparse
import csv
import hashlib
import json
import os
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
from core import WINDOW, HORIZON, BARRIER, CLASSES, samples

OUT = Path("/artifacts/forex_predictor")

def main():
    parser = argparse.ArgumentParser()
    global OUT
    parser.add_argument("--output-dir", default=str(OUT))
    parser.add_argument("--csv", default="/input/XAUUSD_M1.csv")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--max-rows", type=int, default=120000)
    args = parser.parse_args()
    OUT = Path(args.output_dir)
    if not 3000 <= args.max_rows <= 250000 or not 1 <= args.epochs <= 100:
        parser.error("max-rows must be 3000..250000; epochs 1..100")
    import tensorflow as tf
    tf.keras.utils.set_random_seed(42)
    rows = deque(maxlen=args.max_rows)
    previous = None
    with open(args.csv, newline="") as f:
        for row in csv.DictReader(f):
            t = datetime.fromisoformat(row["time"])
            if t.utcoffset() != timedelta(0) or t.second or t.microsecond:
                raise ValueError("CSV must have verified UTC minute timestamps")
            stamp = int(t.timestamp())
            if previous is not None and stamp <= previous:
                raise ValueError("CSV must be strictly chronological")
            previous = stamp
            rows.append((stamp, *[float(row[k]) for k in ("open","high","low","close")]))
    arr = np.asarray(rows, dtype=np.float64)
    if len(arr) < 3000:
        raise ValueError("Insufficient data")
    # Partition raw rows before constructing windows or labels.
    partitions = np.split(arr, [int(len(arr)*.64), int(len(arr)*.80)])
    datasets = [samples(p[:,0], p[:,1:]) for p in partitions]
    (x,y),(vx,vy),(tx,ty) = datasets
    if min(map(len, (y,vy,ty))) < 100 or len(np.unique(y)) != 3:
        raise ValueError("Insufficient contiguous, unambiguous training/validation/test data")
    model = tf.keras.Sequential([
        tf.keras.Input(shape=(WINDOW,4)), tf.keras.layers.Dense(64,activation="relu"),
        tf.keras.layers.LSTM(64,return_sequences=True), tf.keras.layers.Dropout(.25),
        tf.keras.layers.BatchNormalization(), tf.keras.layers.LSTM(32),
        tf.keras.layers.Dropout(.25), tf.keras.layers.BatchNormalization(),
        tf.keras.layers.Dense(16,activation="relu"), tf.keras.layers.Dense(8,activation="relu"),
        tf.keras.layers.Dense(3,activation="softmax")])
    model.compile(optimizer="adam",loss="sparse_categorical_crossentropy",metrics=["accuracy"])
    model.fit(x,y,validation_data=(vx,vy),epochs=args.epochs,batch_size=64,
              callbacks=[tf.keras.callbacks.EarlyStopping(patience=3,restore_best_weights=True)])
    pred = model.predict(tx,verbose=0).argmax(axis=1)
    majority = int(np.bincount(y,minlength=3).argmax())
    matrix = [[int(((ty==i)&(pred==j)).sum()) for j in range(3)] for i in range(3)]
    OUT.mkdir(parents=True,exist_ok=True)
    temp = OUT / "candidate.keras"
    model.save(temp)
    digest = hashlib.sha256(temp.read_bytes()).hexdigest()
    meta = {"classes":list(CLASSES),"window":WINDOW,"horizon":HORIZON,"barrier":BARRIER,
            "model_sha256":digest,"trained_at":datetime.now(timezone.utc).isoformat(),
            "data_end":int(arr[-1,0]),"samples":[len(y),len(vy),len(ty)],
            "test_accuracy":float((pred==ty).mean()),
            "baseline_accuracy":float((ty==majority).mean()),"confusion_matrix":matrix,
            "validated_for_trading":False}
    tmpmeta = OUT / "candidate.json"
    tmpmeta.write_text(json.dumps(meta,indent=2))
    os.replace(temp,OUT/"model.keras")
    os.replace(tmpmeta,OUT/"model.json")
    print(json.dumps(meta,indent=2))

if __name__ == "__main__":
    main()
