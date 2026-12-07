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

# Explicit research training; never replaces the live model.
import re
import subprocess
import sys
from fastapi import HTTPException

RESEARCH = OUT / "research"
training_lock = threading.Lock()
training_process = None
training_job = None

def research_dir(job):
    if not re.fullmatch(r"[a-f0-9]{32}", job):
        raise HTTPException(400,"Invalid selection")
    directory = RESEARCH / job
    if not (directory/"selection.json").is_file():
        raise HTTPException(404,"Selection not found")
    return directory

@app.get("/training/{job}")
def training_status(job: str):
    directory = research_dir(job)
    manifest = json.loads((directory/"selection.json").read_text())
    status = json.loads((directory/"status.json").read_text()) if (directory/"status.json").exists() else {"state":"PREPARED"}
    if status["state"] == "RUNNING":
        with training_lock:
            if training_process is None or training_job != job:
                status = {"state":"INTERRUPTED"}
    metrics = directory/"candidate"/"model.json"
    progress_file = directory/"progress.json"
    progress = json.loads(progress_file.read_text()) if progress_file.exists() else None
    return {"progress":progress,"gpu_enabled":os.getenv("FOREX_GPU_ENABLED")=="1","selection":manifest, "status":status, "metrics":json.loads(metrics.read_text()) if metrics.exists() else None}

@app.post("/training/{job}")
def start_training(job: str, method: str = "new", device: str = "cpu"):
    if method not in ("new","fine_tune") or device not in ("cpu","gpu"):
        raise HTTPException(400,"Invalid training settings")
    if device == "gpu" and os.getenv("FOREX_GPU_ENABLED") != "1":
        raise HTTPException(422,"GPU profile not enabled")
    global training_process, training_job
    directory = research_dir(job)
    manifest = json.loads((directory/"selection.json").read_text())
    if not manifest["ready"]:
        raise HTTPException(422,"At least 3000 eligible M1 candles required")
    if hashlib.sha256((directory/"selection.csv").read_bytes()).hexdigest() != manifest["sha256"]:
        raise HTTPException(409,"Dataset checksum mismatch")
    with training_lock:
        if training_process is not None and training_process.poll() is None:
            raise HTTPException(409,"A training job is already running")
        if (directory/"candidate"/"model.json").exists():
            raise HTTPException(409,"Selection already trained")
        def save_status(state):
            temp = directory/"status.tmp"
            temp.write_text(json.dumps(state))
            temp.replace(directory/"status.json")
        extra = ["--device",device]
        if method == "fine_tune":
            import shutil
            for name in ("model.keras","model.json"):
                shutil.copyfile(OUT/name,directory/("base-"+name))
            extra += ["--base-model",str(directory/"base-model.keras"),"--base-meta",str(directory/"base-model.json")]
        (directory/"progress.json").unlink(missing_ok=True)
        save_status({"state":"RUNNING","method":method,"device":device})
        with (directory/"training.log").open("w") as log:
            try:
                process = subprocess.Popen([sys.executable,"/app/train.py","--csv",str(directory/"selection.csv"),
                    "--output-dir",str(directory/"candidate"),"--progress-file",str(directory/"progress.json"),"--epochs","10","--max-rows",str(max(3000,manifest["eligible_candles"])),*extra],
                    env={**os.environ,"CUDA_VISIBLE_DEVICES":"-1" if device=="cpu" else "0","TF_FORCE_GPU_ALLOW_GROWTH":"true"},
                    stdout=log,stderr=subprocess.STDOUT)
            except Exception:
                save_status({"state":"FAILED","detail":"Could not launch trainer"})
                raise
        training_process = process
        training_job = job
        def finish():
            code = process.wait()
            with training_lock:
                detail = "Candidate saved separately"
                if code != 0:
                    with (directory/"training.log").open("rb") as log:
                        log.seek(max(0,log.seek(0,2)-8192))
                        lines = log.read().decode("utf-8",errors="replace").splitlines()
                    detail = next((line[:500] for line in reversed(lines) if line.startswith(("ValueError:","RuntimeError:","ResourceExhaustedError:","tensorflow.python.framework.errors_impl."))), "Training failed (exit code %s). Inspect training.log." % code)
                save_status({"state":"COMPLETED" if code==0 else "FAILED","exit_code":code,"method":method,"device":device,"detail":detail})
        threading.Thread(target=finish,daemon=True).start()
    return {"state":"RUNNING","method":method,"device":device}
