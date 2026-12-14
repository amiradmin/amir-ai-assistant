"""Historical-only Kalman feature learning, with purged chronological evaluation."""
import numpy as np
from sklearn.linear_model import Ridge, LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman import estimate_trend

def feature_profile(step, short_m15=False):
    if step==900 and short_m15:
        return 24,20,(3,5,10,20)
    if step==3600:
        return 16,12,(3,5,10,15)
    if step==14400:
        return 12,8,(2,3,6,10)
    return 40,20,(5,10,20,30)

def extract_features(history,step,scheduled_gap=None,adaptive=False,short_m15=False):
    minimum,warmup,windows=feature_profile(step,short_m15) if adaptive else (40,20,(5,10,20,30))
    if len(history)<minimum:
        return None
    history=history[-180:]
    k=estimate_trend(history,step,warmup=warmup,scheduled_gap=scheduled_gap)[-1]
    if not k["ready"]:
        return None
    prices=np.array([v["close"] for v in history])
    ref=prices[-1]
    returns=np.diff(np.log(prices))
    x=[k["slope_bps_per_bar"],k["trend_score"],k["innovation_bps"],10000*np.log(k["filtered_price"]/ref)]
    for w in windows:
        x.extend([10000*np.log(ref/prices[-w-1]),10000*np.std(returns[-w:])])
    return np.array(x)

def eligible_windows(bars, step, scheduled_gap=None, adaptive=False, short_m15=False):
    from assistant.kalman_sessions import adjacent
    minimum=feature_profile(step,short_m15)[0] if adaptive else 40
    segment=[]
    for b in bars:
        if b.get("source") not in ("ea_utc","historical_csv") or not np.isfinite(b["close"]) or b["close"]<=0:
            segment=[]
            continue
        if segment and (not adjacent(segment[-1]["time"],b["time"],step,scheduled_gap) or b["source"]!=segment[-1]["source"]):
            segment=[]
        segment.append(b)
        if len(segment)<minimum+5:
            continue
        i=len(segment)-6
        if any(segment[i+h]["time"]!=segment[i]["time"]+h*step for h in range(1,6)):
            continue
        history=segment[max(0,i-179):i+1]
        yield history,segment[i+1:i+6]

def examples(bars, step, scheduled_gap=None, adaptive=False, short_m15=False):
    for history,future in eligible_windows(bars,step,scheduled_gap,adaptive,short_m15):
        x=extract_features(history,step,scheduled_gap,adaptive,short_m15)
        if x is None:
            continue
        actual=np.array([v["close"] for v in future])
        yield history[-1]["time"]+step,future[-1]["time"]+step,x,history[-1]["close"],actual

def evaluate(bars,step):
    data=list(examples(bars,step))
    if len(data)<500:
        return {"status":"INSUFFICIENT_DATA","samples":len(data)}
    origin=np.array([r[0] for r in data]); target=np.array([r[1] for r in data])
    x=np.array([r[2] for r in data]); ref=np.array([r[3] for r in data])
    actual=np.array([r[4] for r in data]); y=10000*np.log(actual/ref[:,None])
    c1,c2=origin[int(len(data)*.6)],origin[int(len(data)*.8)]
    train=(origin<c1)&(target<=c1); val=(origin>=c1)&(origin<c2)&(target<=c2); test=origin>=c2
    fit=(origin<c2)&(target<=c2)
    if min(train.sum(),val.sum(),test.sum())<50:
        return {"status":"INSUFFICIENT_SPLITS","samples":len(data)}
    stats=[]
    for h in range(5):
        def price(model, mask):
            return ref[mask]*np.exp(np.clip(model.predict(x[mask]),-1000,1000)/10000)
        ranked=[]
        for alpha in (1,10,100,1000):
            model=make_pipeline(StandardScaler(),Ridge(alpha=alpha)).fit(x[train],y[train,h])
            ranked.append((float(np.mean(np.abs(price(model,val)-actual[val,h]))),alpha))
        _,alpha=min(ranked)
        model=make_pipeline(StandardScaler(),Ridge(alpha=alpha)).fit(x[fit],y[fit,h])
        prediction=price(model,test); truth=actual[test,h]; reference=ref[test]
        mae=float(np.mean(np.abs(prediction-truth))); baseline=float(np.mean(np.abs(reference-truth)))
        # Binary rise vs non-rise probability, separate from price regression.
        labels=(y[:,h]>0).astype(int)
        probability=None
        if len(np.unique(labels[train]))==2 and len(np.unique(labels[fit]))==2:
            ranked=[]
            for c in (.01,.1,1):
                clf=make_pipeline(StandardScaler(),LogisticRegression(C=c,max_iter=500)).fit(x[train],labels[train])
                p=clf.predict_proba(x[val])[:,1]
                ranked.append((float(np.mean((p-labels[val])**2)),c))
            _,c=min(ranked)
            clf=make_pipeline(StandardScaler(),LogisticRegression(C=c,max_iter=500)).fit(x[fit],labels[fit])
            p=clf.predict_proba(x[test])[:,1]
            probability={"brier":float(np.mean((p-labels[test])**2)),
                         "baseline_brier":float(np.mean((float(labels[fit].mean())-labels[test])**2)),
                         "accuracy":float(100*np.mean((p>=.5)==labels[test]))}
        stats.append({"horizon":h+1,"n":int(test.sum()),"alpha":alpha,"mae":mae,"baseline_mae":baseline,
                      "accuracy":float(100*np.mean(np.sign(prediction-reference)==np.sign(truth-reference))),
                      "probability":probability,"beats_baseline":mae<baseline})
    return {"status":"RESEARCH_ONLY","samples":len(data),"train_n":int(train.sum()),"validation_n":int(val.sum()),
            "test_n":int(test.sum()),"holdout_start":int(c2),"stats":stats}
