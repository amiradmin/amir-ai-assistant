"""Local, trusted model artifacts, chronological calibration and bounded GPU use."""
import os
import json
import logging
from pathlib import Path
from math import isfinite
from datetime import datetime, timezone

LOG=logging.getLogger(__name__)
NEURAL=("lstm","gru")
VERSION=2
_TF=None


def tensorflow_device():
    global _TF
    if _TF is not None:
        return _TF
    import tensorflow as tf
    devices=tf.config.list_physical_devices("GPU")
    requested=os.getenv("FORECAST_DEVICE","auto").lower()
    gpu=False
    if requested!="cpu" and devices:
        try:
            tf.config.set_visible_devices(devices[:1],"GPU")
            # Reserve space for the desktop and other GPU workloads.
            tf.config.set_logical_device_configuration(devices[0],[
                tf.config.LogicalDeviceConfiguration(memory_limit=int(os.getenv("FORECAST_GPU_MEMORY_MB","1536")))])
            gpu=True
        except (RuntimeError,ValueError):
            LOG.exception("GPU configuration failed; using CPU device")
    _TF=(tf,"GPU" if gpu else "CPU")
    return _TF


def sequence(bars):
    from assistant.forecast_models import features
    if features(bars) is None:
        return None
    tail=bars[-32:]
    # Dimensionless per-bar features; reference is known at origin.
    ref=tail[-1][4]
    return [[100*(b[k]/ref-1) for k in (1,2,3,4)]+[100*(b[4]/b[1]-1)] for b in tail]


def train_cached(name,frame,x,y,current,reference,cutoff,progress=lambda **kw:None):
    import numpy as np
    import joblib
    from assistant.forecast_models import MIN_TRAIN,make_model
    root=Path(os.getenv("FORECAST_MODEL_DIR","/app/artifacts/direct_models"))
    root.mkdir(parents=True,exist_ok=True)
    manifest=root/(name+"-"+frame+".json")
    neural=name in NEURAL
    requested=os.getenv("FORECAST_DEVICE","auto").lower()
    if requested not in ("auto","cpu","gpu"):
        raise ValueError("FORECAST_DEVICE must be auto, cpu or gpu")
    interval=max(3600,int(os.getenv("FORECAST_RETRAIN_SECONDS","21600")))
    metadata=None
    model=None
    tf=None
    if neural:
        tf,device=tensorflow_device()
    else:
        device="CPU"
        if name=="xgboost" and requested!="cpu" and os.getenv("FORECAST_GPU_IMAGE")=="1":
            _,device=tensorflow_device()
    try:
        metadata=json.loads(manifest.read_text())
        if (metadata["version"]!=VERSION or metadata["cutoff"]>cutoff or cutoff-metadata["cutoff"]>=interval
                or metadata["requested"]!=requested or metadata["preferred_device"]!=device):
            metadata=None
        else:
            path=root/metadata["file"]
            if path.parent!=root or not path.is_file():
                raise ValueError("Missing model artifact")
            if neural:
                with tf.device("/GPU:0" if device=="GPU" else "/CPU:0"):
                    model=tf.keras.models.load_model(path,compile=False)
            else:
                model=joblib.load(path)
                if name=="xgboost":
                    model.set_params(device="cuda" if device=="GPU" else "cpu")
    except (OSError,ValueError,KeyError,TypeError):
        metadata=None
        model=None
    if model is None:
        if len(x)<MIN_TRAIN:
            progress(state="INSUFFICIENT_DATA",samples=len(x))
            return None
        split=int(len(x)*.8)
        def fit(on):
            progress(state="TRAINING",device=on,samples=len(x),epoch=0)
            if neural:
                tf.keras.backend.clear_session()
                tf.keras.utils.set_random_seed(42)
                with tf.device("/GPU:0" if on=="GPU" else "/CPU:0"):
                    layer=tf.keras.layers.LSTM if name=="lstm" else tf.keras.layers.GRU
                    net=tf.keras.Sequential([tf.keras.Input(shape=(32,5)),layer(24),tf.keras.layers.Dense(12,activation="relu"),tf.keras.layers.Dense(1)])
                    net.compile(optimizer=tf.keras.optimizers.Adam(.001),loss="huber")
                    class Status(tf.keras.callbacks.Callback):
                        def on_epoch_end(self,epoch,logs=None):
                            progress(state="TRAINING",device=on,epoch=epoch+1,epochs=12,samples=len(x))
                    # Calibration is not used for early stopping/model selection.
                    net.fit(np.asarray(x[:split],dtype="float32"),np.asarray(y[:split],dtype="float32"),
                            epochs=12,batch_size=64,shuffle=False,verbose=0,callbacks=[Status()])
                    pred=net.predict(np.asarray(x[split:],dtype="float32"),verbose=0).reshape(-1)
                return net,pred
            net=make_model(name)
            if name=="xgboost":
                net.set_params(tree_method="hist",device="cuda" if on=="GPU" else "cpu")
            net.fit(x[:split],y[:split])
            return net,net.predict(x[split:])
        preferred=device
        try:
            model,validation=fit(device)
        except Exception:
            if device!="GPU":
                raise
            LOG.exception("%s GPU training failed; retrying on CPU",name)
            device="CPU"
            model,validation=fit(device)
        residuals=sorted(float(a-b) for a,b in zip(y[split:],validation))
        if not residuals or not all(isfinite(v) for v in residuals):
            return None
        suffix=".keras" if neural else ".joblib"
        filename=f"{name}-{frame}-{cutoff}{suffix}"
        target=root/filename
        temp=root/(filename+".tmp"+suffix)
        if neural:
            model.save(temp)
        else:
            joblib.dump(model,temp)
        os.replace(temp,target)
        metadata={"version":VERSION,"file":filename,"cutoff":cutoff,"requested":requested,
                  "preferred_device":preferred,"training_device":device,"trained_at":datetime.now(timezone.utc).isoformat(),
                  "train_samples":split,"calibration_samples":len(residuals),
                  "validation_mae_pct":sum(abs(v) for v in residuals)/len(residuals),
                  "residual_low":residuals[int(.1*(len(residuals)-1))],
                  "residual_high":residuals[int(.9*(len(residuals)-1))]}
        tmp=manifest.with_suffix(".tmp")
        tmp.write_text(json.dumps(metadata,allow_nan=False))
        os.replace(tmp,manifest)
        for old in root.glob(f"{name}-{frame}-*{suffix}"):
            if old!=target:
                old.unlink(missing_ok=True)
    else:
        device=metadata["training_device"]
    def infer(on):
        if neural:
            with tf.device("/GPU:0" if on=="GPU" else "/CPU:0"):
                return float(model.predict(np.asarray([current],dtype="float32"),verbose=0).reshape(-1)[0])
        if name=="xgboost":
            model.set_params(device="cuda" if on=="GPU" else "cpu")
        return float(model.predict([current])[0])
    try:
        change=infer(device)
    except Exception:
        if device!="GPU":
            raise
        LOG.exception("GPU inference failed; retrying on CPU")
        device="CPU"
        change=infer(device)
    prices=[reference*(1+r/100) for r in (change+min(metadata["residual_low"],0),change,change+max(metadata["residual_high"],0))]
    if not all(isfinite(v) and v>0 for v in prices):
        return None
    progress(state="READY",device=device,trained_at=metadata["trained_at"],samples=metadata["train_samples"])
    return {"low":prices[0],"predicted_close":prices[1],"high":prices[2],
            **{k:metadata[k] for k in ("trained_at","cutoff","training_device","train_samples","calibration_samples","validation_mae_pct")},
            "inference_device":device}
