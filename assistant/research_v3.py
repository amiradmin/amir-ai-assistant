"""Validation-only model comparison. Final test period is excluded before feature computation."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, log_loss, confusion_matrix, classification_report
from .data import load_candles
from .features import FEATURES, make_examples
from .market_intelligence import indicators_v3 as indicators, session_segments

TRAIN_END = pd.Timestamp("2025-10-16 18:15", tz="UTC")
HOLDOUT_START = pd.Timestamp("2026-05-14 10:00", tz="UTC")
EXTRA = ["spearman","ribbon_width_atr","ema_slope_10","ema_slope_50","hurst_128","autocorrelation_1","relative_tick_volume"]

def metrics(y,p):
    pred=p.argmax(axis=1)
    return dict(accuracy=accuracy_score(y,pred),balanced_accuracy=balanced_accuracy_score(y,pred),
        macro_f1=f1_score(y,pred,labels=[0,1,2],average="macro",zero_division=0),
        log_loss=log_loss(y,p,labels=[0,1,2]),confusion_matrix=confusion_matrix(y,pred,labels=[0,1,2]).tolist(),
        per_class=classification_report(y,pred,labels=[0,1,2],target_names=["DOWN","FLAT","UP"],output_dict=True,zero_division=0))

def prepare(candles):
    d=candles.loc[candles.time < HOLDOUT_START].copy().reset_index(drop=True)
    base=make_examples(d)
    extra=indicators(d)
    extra=extra[["time",*EXTRA]].replace([np.inf,-np.inf],np.nan)
    # Missing indicators are informative; fit imputation on train only below.
    data=base.merge(extra,on="time",validate="one_to_one")
    train=data.loc[data.time+pd.Timedelta("1h")<TRAIN_END].copy()
    val=data.loc[data.time>=TRAIN_END].copy()
    if min(len(train),len(val))<400 or any(set(g.target)!={0,1,2} for g in (train,val)):
        raise ValueError("Insufficient samples or missing classes")
    return train,val

def run(csv,out):
    import tensorflow as tf
    source=Path(csv)
    train,val=prepare(load_candles(source))
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    y=train.target.to_numpy()
    vy=val.target.to_numpy()
    prior=np.bincount(y,minlength=3)/len(y)
    report=dict(mode="VALIDATION_ONLY", revision="v3-maintenance-hypothesis", candidate_bridges=int(session_segments(load_candles(source).loc[lambda d: d.time < HOLDOUT_START])[1].sum()),holdout_start=str(HOLDOUT_START),train_end=str(TRAIN_END),
        data_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),rows={"train":len(train),"validation":len(val)},
        missing_train=train[EXTRA].isna().mean().to_dict(),missing_validation=val[EXTRA].isna().mean().to_dict(),
        models={"class_prior":metrics(vy,np.tile(prior,(len(vy),1)))})
    for name,cols in [("baseline",list(FEATURES)),("intelligence",list(FEATURES)+EXTRA)]:
        a=train[cols].copy()
        b=val[cols].copy()
        med=a.median().fillna(0)
        for c in cols:
            if c in EXTRA:
                a[c+"_missing"]=a[c].isna().astype(float)
                b[c+"_missing"]=b[c].isna().astype(float)
        a=a.fillna(med).to_numpy(np.float32)
        b=b.fillna(med).to_numpy(np.float32)
        lr=make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000))
        lr.fit(a,y)
        report["models"][name+"_logistic"]=metrics(vy,lr.predict_proba(b))
        for weighted in (False,True):
            tf.keras.backend.clear_session()
            tf.keras.utils.set_random_seed(42)
            norm=tf.keras.layers.Normalization()
            norm.adapt(a)
            model=tf.keras.Sequential([tf.keras.Input(shape=(a.shape[1],)),norm,
                tf.keras.layers.Dense(32,activation="relu",kernel_regularizer=tf.keras.regularizers.L2(.001)),
                tf.keras.layers.Dropout(.2),tf.keras.layers.Dense(16,activation="relu"),tf.keras.layers.Dense(3,activation="softmax")])
            model.compile(optimizer=tf.keras.optimizers.Adam(.001),loss="sparse_categorical_crossentropy")
            weights={i:float(1/(3*prior[i])) for i in range(3)} if weighted else None
            hist=model.fit(a,y,validation_data=(b,vy),epochs=50,batch_size=128,class_weight=weights,
                callbacks=[tf.keras.callbacks.EarlyStopping(monitor="val_loss",patience=5,restore_best_weights=True)],verbose=2)
            key=name+("_weighted" if weighted else "_dense")
            report["models"][key]=metrics(vy,model.predict(b,verbose=0))
            report["models"][key]["epochs"]=len(hist.history["loss"])
            model.save(out/(key+".keras"))
        (out/(name+"_preprocessing.json")).write_text(json.dumps({"columns":cols,"median":med.to_dict(),"missing_flags":[c for c in cols if c in EXTRA]},indent=2))
    report["limitations"]=["Validation reused for early stopping and comparison; not independent performance.","No walk-forward, cost simulation or calibration yet.","No live signals. Historical timezone and candidate maintenance gaps are unverified; observed-bar Hurst is not wall-clock Hurst."]
    (out/"report.json").write_text(json.dumps(report,indent=2))
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--csv",required=True)
    p.add_argument("--out",required=True)
    args=p.parse_args()
    print(json.dumps(run(args.csv,args.out),indent=2))
