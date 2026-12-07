import hashlib
import logging
import json
import os
import threading
import time
from pathlib import Path
from urllib.request import urlopen
import numpy as np
from fastapi import FastAPI
from core import WINDOW,HORIZON,BARRIER,CLASSES,normalize,valid_prices

app = FastAPI(title="Experimental Forex Predictor")
OUT = Path("/artifacts/forex_predictor")
lock = threading.Lock()
cached = None
cached_digest = None

def result(status, **extra):
    return dict(status=status,monitor_only=True,validated_for_trading=False,
                symbol="XAUUSD_l",timeframe="M1",horizon=HORIZON,barrier=BARRIER,**extra)

@app.get("/health")
def health():
    return {"status":"ok","monitor_only":True}

@app.get("/predict")
def predict():
    global cached,cached_digest
    with lock:
        try:
            meta = json.loads((OUT/"model.json").read_text())
            path = OUT/"model.keras"
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if (digest != meta["model_sha256"] or meta["classes"] != list(CLASSES)
                or meta["window"] != WINDOW or meta["horizon"] != HORIZON or meta["barrier"] != BARRIER):
                return result("MODEL_MISMATCH")
        except FileNotFoundError:
            return result("MODEL_NOT_TRAINED")
        except Exception:
            return result("MODEL_INVALID")
        try:
            url = os.getenv("MARKET_API","http://market-api:8030") + "/market?symbol=XAUUSD_l&timeframe=M1&limit=100"
            with urlopen(url,timeout=5) as response:
                bars = json.load(response)["bars"]
            if len(bars) != WINDOW:
                return result("INSUFFICIENT_DATA",metrics=meta)
            times = np.asarray([b["time"] for b in bars])
            if not (60 <= time.time()-times[-1] <= 300):
                return result("STALE_OR_UNCLOSED_DATA",metrics=meta)
            if times[-1] <= meta["data_end"]:
                return result("NOT_OUT_OF_SAMPLE",metrics=meta)
            if not (np.diff(times)==60).all():
                return result("DATA_GAP",metrics=meta)
            if any(b.get("source") not in ("ea_utc","ea_corrected_utc","historical_csv") for b in bars):
                return result("UNVERIFIED_DATA_SOURCE",metrics=meta)
            prices = np.asarray([[b[k] for k in ("open","high","low","close")] for b in bars])
            if not valid_prices(prices):
                return result("INVALID_DATA",metrics=meta)
            x = normalize(prices)
        except Exception:
            return result("MARKET_DATA_UNAVAILABLE",metrics=meta)
        try:
            if cached_digest != digest:
                import tensorflow as tf
                cached = tf.keras.models.load_model(path,compile=False)
                cached_digest = digest
            prob = np.asarray(cached(x[None],training=False))[0]
            if prob.shape != (3,) or not np.isfinite(prob).all() or not np.isclose(prob.sum(),1):
                return result("INVALID_OUTPUT",metrics=meta)
            return result("EXPERIMENTAL",probabilities=dict(zip(CLASSES,map(float,prob))),
                          as_of=int(times[-1]),reference_price=float(prices[-1,3]),metrics=meta)
        except Exception:
            logging.getLogger(__name__).exception("Forex model inference failed")
            return result("INFERENCE_FAILED",metrics=meta)
