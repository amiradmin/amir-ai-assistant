"""Original gold adaptation of the lagged dense-network concept in
https://github.com/arshchawla21/deep-learning-trading-bot (scripts/model.py).
Research only; no broker actions. Fixed 64-bar causal window."""
import argparse, hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd
from .data import load_candles

TRAIN_END=pd.Timestamp("2025-10-16 18:15",tz="UTC")
HOLDOUT=pd.Timestamp("2026-05-14 10:00",tz="UTC")
CAL_START=pd.Timestamp("2026-03-01",tz="UTC")
HORIZON=4
WINDOW=64
VERSION="gold-dense-v1"
BASE=("ret","direction","ema_dist","macd","signal","range_pos","vol")
COLS=[f"{name}_{lag}" for name in BASE for lag in range(3)]
ROOT=Path("artifacts/gold-brain-v1")

def features(frame):
    d=frame.copy().reset_index(drop=True)
    t=pd.to_datetime(d.time,utc=True)
    c=d.close.astype(float)
    # Finite rolling windows ensure identical training and inference context.
    r=np.log(c/c.shift())
    def finite_ema(x,n):
        weights=(1-2/(n+1))**np.arange(31,-1,-1)
        weights/=weights.sum()
        return x.rolling(32).apply(lambda a: np.dot(a,weights),raw=True)
    macd=(finite_ema(c,12)-finite_ema(c,26))/c
    lo=r.rolling(48).min()
    hi=r.rolling(48).max()
    f=pd.DataFrame({"ret":r,"direction":(r>0).astype(float),
        "ema_dist":c/finite_ema(c,32)-1,"macd":macd,
        "signal":macd.rolling(9).mean(),
        "range_pos":((r-lo)/(hi-lo).replace(0,np.nan)).mask(hi.eq(lo),.5),
        "vol":r.rolling(12).std()})
    out=pd.DataFrame({f"{name}_{lag}":f[name].shift(lag) for name in BASE for lag in range(3)})
    ok=t.diff().eq(pd.Timedelta(minutes=15)).rolling(WINDOW-1).sum().eq(WINDOW-1)
    out["time"]=t
    return out.loc[ok].replace([np.inf,-np.inf],np.nan).dropna()

def prepare(d):
    d=d.loc[d.time<HOLDOUT].reset_index(drop=True)
    f=features(d)
    ret=d.close.shift(-HORIZON)/d.close-1
    ok=pd.Series(True,index=d.index)
    for k in range(1,HORIZON+1):
        ok &= d.time.shift(-k)-d.time==pd.Timedelta(minutes=15*k)
    f=f.loc[f.index.intersection(d.index[ok])].copy()
    f["target"]=np.where(ret.loc[f.index]>.0015,2,np.where(ret.loc[f.index]<-.0015,0,1))
    end=f.time+pd.Timedelta(hours=1)
    groups=[f.loc[end<TRAIN_END],f.loc[(f.time>=TRAIN_END)&(end<CAL_START)],f.loc[f.time>=CAL_START]]
    if any(len(g)<400 or set(g.target)!={0,1,2} for g in groups):
        raise ValueError("Insufficient contiguous examples or missing classes")
    return groups

def probabilities(logits,temp):
    z=np.asarray(logits,dtype=float)/temp
    z-=z.max(axis=1,keepdims=True)
    p=np.exp(z)
    return p/p.sum(axis=1,keepdims=True)

def train(csv,out):
    import tensorflow as tf
    from sklearn.metrics import log_loss,balanced_accuracy_score
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from scipy.optimize import minimize_scalar
    a,b,c=prepare(load_candles(csv))
    x=lambda g:g[COLS].to_numpy(np.float32)
    y=lambda g:g.target.to_numpy(int)
    tf.keras.utils.set_random_seed(100)
    norm=tf.keras.layers.Normalization()
    norm.adapt(x(a))
    layers=[tf.keras.Input(shape=(len(COLS),)),norm]
    for _ in range(3):
        layers.extend([tf.keras.layers.Dense(100,activation="relu"),tf.keras.layers.Dropout(.3)])
    model=tf.keras.Sequential(layers+[tf.keras.layers.Dense(3)])
    model.compile(optimizer=tf.keras.optimizers.Adam(.0001),loss=tf.keras.losses.SparseCategoricalCrossentropy(from_logits=True))
    model.fit(x(a),y(a),validation_data=(x(b),y(b)),epochs=100,batch_size=128,
        callbacks=[tf.keras.callbacks.EarlyStopping(patience=7,restore_best_weights=True)],verbose=2)
    logits=model.predict(x(c),verbose=0)
    temp=float(minimize_scalar(lambda t:log_loss(y(c),probabilities(logits,t),labels=[0,1,2]),bounds=(.2,10),method="bounded").x)
    p=probabilities(logits,temp)
    lr=make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000)).fit(x(a),y(a))
    prior=np.bincount(y(a),minlength=3)/len(a)
    report={"version":VERSION,"symbol":"XAUUSD_l","timeframe":"M15","horizon":HORIZON,
        "columns":COLS,"temperature":temp,"holdout_start":str(HOLDOUT),"mode":"EXPERIMENTAL_ONLY",
        "data_sha256":hashlib.sha256(Path(csv).read_bytes()).hexdigest(),
        "rows":[len(a),len(b),len(c)],"calibration_log_loss":log_loss(y(c),p,labels=[0,1,2]),
        "uncalibrated_log_loss":log_loss(y(c),probabilities(logits,1),labels=[0,1,2]),
        "prior_log_loss":log_loss(y(c),np.tile(prior,(len(c),1)),labels=[0,1,2]),
        "logistic_log_loss":log_loss(y(c),lr.predict_proba(x(c)),labels=[0,1,2]),
        "balanced_accuracy":balanced_accuracy_score(y(c),p.argmax(1)),
        "limitations":["Calibration metrics are not independent test results","No cost backtest or verified trading edge","Historical timezone verification pending"]}
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    model.save(out/"model.keras")
    (out/"report.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))
    return report

def predict(bars,root=ROOT,now=None):
    root=Path(root)
    base={"mode":"EXPERIMENTAL_ONLY","decision":"WAIT","symbol":"XAUUSD_l","timeframe":"M15"}
    if not (root/"report.json").is_file() or not (root/"model.keras").is_file():
        return dict(base,reason="MODEL_NOT_TRAINED")
    if len(bars)<WINDOW:
        return dict(base,reason="INSUFFICIENT_BARS")
    d=pd.DataFrame(bars)
    d["time"]=pd.to_datetime(d.time,unit="s",utc=True)
    now=pd.Timestamp.now(tz="UTC") if now is None else now
    age=now-(d.time.iloc[-1]+pd.Timedelta(minutes=15))
    if age<pd.Timedelta(0) or age>pd.Timedelta(minutes=30):
        return dict(base,reason="STALE_OR_UNCLOSED_BAR")
    f=features(d)
    if f.empty or f.time.iloc[-1]!=d.time.iloc[-1]:
        return dict(base,reason="DATA_GAP")
    report=json.loads((root/"report.json").read_text())
    if report["version"]!=VERSION or report["columns"]!=COLS or report["symbol"]!="XAUUSD_l":
        return dict(base,reason="MODEL_SCHEMA_MISMATCH")
    import tensorflow as tf
    model=tf.keras.models.load_model(root/"model.keras",compile=False)
    p=probabilities(model(f[COLS].tail(1).to_numpy(np.float32),training=False).numpy(),report["temperature"])[0]
    if not np.isfinite(p).all():
        return dict(base,reason="INVALID_PREDICTION")
    return dict(base,reason="RESEARCH_ONLY_NO_VALIDATED_EDGE",as_of=str(d.time.iloc[-1]),
        probabilities=dict(zip(("DOWN","FLAT","UP"),map(float,p))),horizon_minutes=60,
        model=VERSION,confidence=float(p.max()))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--csv",required=True)
    p.add_argument("--out",default=str(ROOT))
    a=p.parse_args()
    train(a.csv,a.out)
