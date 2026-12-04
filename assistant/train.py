"""Train an offline direction classifier: no broker orders or live signals."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, log_loss
from .data import load_candles
from .features import FEATURES, HORIZON, make_examples
from .splits import chronological_split


def run(csv_path: str, out_dir: str) -> dict:
    # Heavy ML import is intentionally deferred so basic data tests can run
    # without loading TensorFlow.
    import tensorflow as tf

    source = Path(csv_path)
    candles = load_candles(source)
    examples = make_examples(candles)
    train, val, test = chronological_split(examples, horizon=HORIZON)
    if min(len(train), len(val), len(test)) < 50:
        raise ValueError("Not enough usable training examples")

    x_train = train[list(FEATURES)].to_numpy(dtype=np.float32)
    y_train = train["target"].to_numpy(dtype=np.int64)
    x_val = val[list(FEATURES)].to_numpy(dtype=np.float32)
    y_val = val["target"].to_numpy(dtype=np.int64)
    x_test = test[list(FEATURES)].to_numpy(dtype=np.float32)
    y_test = test["target"].to_numpy(dtype=np.int64)

    tf.keras.utils.set_random_seed(42)
    normalizer = tf.keras.layers.Normalization()
    normalizer.adapt(x_train)
    model = tf.keras.Sequential([
        tf.keras.Input(shape=(len(FEATURES),)),
        normalizer,
        tf.keras.layers.Dense(32, activation="relu", kernel_regularizer=tf.keras.regularizers.L2(.001)),
        tf.keras.layers.Dropout(.2),
        tf.keras.layers.Dense(16, activation="relu"),
        tf.keras.layers.Dense(3, activation="softmax"),
    ])
    model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=.001),
                  loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    hist = model.fit(x_train, y_train, validation_data=(x_val, y_val), batch_size=32, epochs=50,
                     callbacks=[tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=5, restore_best_weights=True)],
                     verbose=0)
    # Validation only governs training and hyperparameter selection.
    probabilities = model.predict(x_test, verbose=0)
    predictions = probabilities.argmax(axis=1)
    baseline_class = int(np.bincount(y_train, minlength=3).argmax())
    report = {
        "mode": "OFFLINE_CLASSIFICATION_RESEARCH_ONLY",
        "symbol": "XAUUSD",
        "timeframe": "M15",
        "horizon_bars": HORIZON,
        "neutral_return": .0015,
        "classes": {"0": "DOWN", "1": "FLAT", "2": "UP"},
        "data_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "features": list(FEATURES),
        "rows": {"candles": int(len(candles)), "examples": int(len(examples)),
                 "train": int(len(train)), "validation": int(len(val)), "test": int(len(test))},
        "periods": {name: [str(g["time"].min()), str(g["time"].max())]
                    for name, g in (("train", train), ("validation", val), ("test", test))},
        "epochs_trained": len(hist.history["loss"]),
        "majority_baseline": {
            "class": baseline_class,
            "test_accuracy": float(accuracy_score(y_test, np.full_like(y_test, baseline_class))),
        },
        "neural_network": {
            "test_accuracy": float(accuracy_score(y_test, predictions)),
            "test_log_loss": float(log_loss(y_test, probabilities, labels=[0, 1, 2])),
            "test_confusion_matrix": confusion_matrix(y_test, predictions, labels=[0, 1, 2]).tolist(),
        },
        "limitations": [
            "Classification accuracy is not a trading return or profitable signal.",
            "No spreads, fees, slippage, swaps or market impact included.",
            "No independent walk-forward evaluation or probability calibration yet.",
            "Do not use model for live trading decisions before validation.",
        ],
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    model.save(out / "direction.keras")
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, help="Closed M15 OHLC CSV")
    parser.add_argument("--out", default="artifacts/direction-v1")
    args = parser.parse_args()
    print(json.dumps(run(args.csv, args.out), indent=2))


if __name__ == "__main__":
    main()
