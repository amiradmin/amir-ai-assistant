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
    parser.add_argument("--progress-file", type=Path)
    parser.add_argument("--base-model", type=Path)
    parser.add_argument("--base-meta", type=Path)
    parser.add_argument("--device", choices=["cpu","gpu"], default="cpu")
    parser.add_argument("--csv", default="/input/XAUUSD_M1.csv")
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--max-rows", type=int, default=120000)
    args = parser.parse_args()
    OUT = Path(args.output_dir)
    if not 3000 <= args.max_rows <= 250000 or not 1 <= args.epochs <= 100:
        parser.error("max-rows must be 3000..250000; epochs 1..100")
    def progress(stage, **fields):
        if args.progress_file:
            tmp = args.progress_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"stage":stage,"epochs":args.epochs,**fields}, allow_nan=False))
            tmp.replace(args.progress_file)
    progress("Checking dataset")
    import tensorflow as tf
    if args.device == "gpu":
        devices = tf.config.list_physical_devices("GPU")
        if not devices: raise ValueError("GPU requested but unavailable")
        for gpu in devices: tf.config.experimental.set_memory_growth(gpu, True)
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
    base_meta = None
    if args.base_model:
        base_meta = json.loads(args.base_meta.read_text())
        if hashlib.sha256(args.base_model.read_bytes()).hexdigest() != base_meta["model_sha256"]:
            raise ValueError("Base model checksum mismatch")
        if (base_meta["classes"] != list(CLASSES) or base_meta["window"] != WINDOW or base_meta["horizon"] != HORIZON or base_meta["barrier"] != BARRIER):
            raise ValueError("Base model configuration mismatch")
        if partitions[1][0,0] <= base_meta["data_end"]:
            raise ValueError("Fine-tuning validation and test must be strictly newer than base model data_end")
        partitions[0] = partitions[0][partitions[0][:,0] > base_meta["data_end"]]
        if len(partitions[0]) < WINDOW+HORIZON: raise ValueError("Not enough new training candles after base model cutoff")
    progress("Building training windows")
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
    if args.base_model:
        model = tf.keras.models.load_model(args.base_model,compile=False)
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=0.0001 if args.base_model else 0.001),loss="sparse_categorical_crossentropy",metrics=["accuracy"])
    class Progress(tf.keras.callbacks.Callback):
        def on_epoch_begin(self, epoch, logs=None):
            self.epoch = epoch
            progress("Training", epoch=epoch+1, completed_epochs=epoch, batch=0, batches=self.params.get("steps") or 1)
        def on_train_batch_end(self, batch, logs=None):
            steps = self.params.get("steps") or 1
            if batch % 20 == 0 or batch+1 == steps:
                progress("Training", epoch=self.epoch+1, completed_epochs=self.epoch, batch=batch+1, batches=steps)
        def on_epoch_end(self, epoch, logs=None):
            metrics = {k:float(v) for k,v in (logs or {}).items() if np.isfinite(v)}
            progress("Epoch completed", epoch=epoch+1, completed_epochs=epoch+1, metrics=metrics)
    model.fit(x,y,validation_data=(vx,vy),epochs=args.epochs,batch_size=64,
              callbacks=[Progress(),tf.keras.callbacks.EarlyStopping(patience=3,restore_best_weights=True)])
    progress("Evaluating held-out test data")
    pred = model.predict(tx,verbose=0).argmax(axis=1)
    majority = int(np.bincount(y,minlength=3).argmax())
    matrix = [[int(((ty==i)&(pred==j)).sum()) for j in range(3)] for i in range(3)]
    OUT.mkdir(parents=True,exist_ok=True)
    temp = OUT / "candidate.keras"
    progress("Saving candidate")
    model.save(temp)
    digest = hashlib.sha256(temp.read_bytes()).hexdigest()
    meta = {"classes":list(CLASSES),"window":WINDOW,"horizon":HORIZON,"barrier":BARRIER,
            "model_sha256":digest,"trained_at":datetime.now(timezone.utc).isoformat(),
            "data_end":int(arr[-1,0]),"samples":[len(y),len(vy),len(ty)],
            "test_accuracy":float((pred==ty).mean()),
            "baseline_accuracy":float((ty==majority).mean()),"confusion_matrix":matrix,
            "training_method":"fine_tune" if base_meta else "new", "device":args.device,
            "base_model_sha256":base_meta["model_sha256"] if base_meta else None,
            "validated_for_trading":False}
    tmpmeta = OUT / "candidate.json"
    tmpmeta.write_text(json.dumps(meta,indent=2))
    os.replace(temp,OUT/"model.keras")
    os.replace(tmpmeta,OUT/"model.json")
    progress("Completed")
    print(json.dumps(meta,indent=2))

if __name__ == "__main__":
    main()
