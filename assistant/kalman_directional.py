"""Directional research only. Disjoint purged fit/calibration/selection/test."""
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_learning import eligible_windows, extract_features
from assistant.kalman_regime import classify, REGIMES

def features(history,step):
    short=step==900
    state=classify(history,step)
    if state["regime"] not in REGIMES:
        return None
    x=extract_features(history,step,adaptive=short,short_m15=short)
    if x is None:
        return None
    x=np.r_[x,[state["efficiency"],state["volatility_ratio"],state["net_return_bps"]],
            [float(state["regime"]==r) for r in REGIMES]]
    return x if np.isfinite(x).all() else None

def reliability(p,y):
    bins=[]
    for i in range(10):
        mask=(p>=i/10)&((p<(i+1)/10) if i<9 else (p<=1))
        n=int(mask.sum())
        if n:
            bins.append({"n":n,"mean_probability":float(p[mask].mean()),"observed_frequency":float(y[mask].mean())})
    return bins

def decisions(p,threshold):
    return np.where(p>=threshold,1,np.where(p<=1-threshold,-1,0))

def score(actions,returns,cost):
    active=actions!=0
    n=int(active.sum())
    net=actions[active]*returns[active]-cost
    return {"n":len(actions),"signals":n,"buy":int((actions==1).sum()),"sell":int((actions==-1).sum()),
            "wait":int((~active).sum()),"coverage":float(active.mean()),
            "directional_accuracy":float(np.mean(actions[active]==np.sign(returns[active]))) if n else None,
            "mean_net_bps":float(net.mean()) if n else None,
            "net_positive_rate":float(np.mean(net>0)) if n else None,
            "mean_net_bps_per_origin":float(net.sum()/len(actions))}

def evaluate(bars,step,cost_bps=2.0):
    data=[]
    short=step==900
    for history,future in eligible_windows(bars,step,adaptive=short,short_m15=short):
        x=features(history,step)
        if x is None:
            continue
        ref=history[-1]["close"]
        data.append((history[-1]["time"]+step,future[-1]["time"]+step,x,
                     10000*(np.array([b["close"] for b in future])/ref-1)))
    return evaluate_samples(data,cost_bps)

def evaluate_samples(data,cost_bps=2.0,split=None,observer=None):
    n=len(data)
    if n<1000:
        return {"status":"INSUFFICIENT_DATA","samples":n,"minimum":1000}
    origin=np.array([r[0] for r in data]); target=np.array([r[1] for r in data])
    x=np.array([r[2] for r in data]); ret=np.array([r[3] for r in data])
    a,b,c=[origin[int(n*f)] for f in (.5,.65,.8)] if split is None else split
    fit=(origin<a)&(target<=a)
    cal=(origin>=a)&(origin<b)&(target<=b)
    val=(origin>=b)&(origin<c)&(target<=c)
    test=origin>=c
    if min(fit.sum(),cal.sum(),val.sum(),test.sum())<100:
        return {"status":"INSUFFICIENT_SPLITS","samples":n}
    stats=[]
    for h in range(5):
        y=(ret[:,h]>0).astype(int)
        if len(np.unique(y[fit]))<2 or len(np.unique(y[cal]))<2:
            stats.append({"horizon":h+1,"status":"INSUFFICIENT_CLASSES"})
            continue
        candidates=[]
        models=[("LOGISTIC",make_pipeline(StandardScaler(),LogisticRegression(C=.1,max_iter=500))),
                ("GRADIENT_BOOSTING",HistGradientBoostingClassifier(max_iter=80,max_leaf_nodes=15,min_samples_leaf=50,l2_regularization=10,random_state=42))]
        def logits(p):
            p=np.clip(p,1e-6,1-1e-6)
            return np.log(p/(1-p)).reshape(-1,1)
        for name,model in models:
            model.fit(x[fit],y[fit])
            calibrator=LogisticRegression(C=1,max_iter=500).fit(logits(model.predict_proba(x[cal])[:,1]),y[cal])
            raw=model.predict_proba(x[val])[:,1]
            p=calibrator.predict_proba(logits(raw))[:,1]
            candidates.append((float(np.mean((p-y[val])**2)),name,model,calibrator))
        _,name,model,calibrator=min(candidates,key=lambda v:v[0])
        def probability(mask):
            raw=model.predict_proba(x[mask])[:,1]
            return raw,calibrator.predict_proba(logits(raw))[:,1]
        _,pv=probability(val)
        base=float(y[fit].mean())
        val_brier=float(np.mean((pv-y[val])**2))
        baseline_val_brier=float(np.mean((base-y[val])**2))
        threshold=None
        best=0.0
        # Reject thresholds without sufficient validation signals or positive
        # hypothetical net movement; never tune on the final holdout.
        if val_brier<baseline_val_brier:
            for t in (.55,.60,.65,.70,.75,.80):
                s=score(decisions(pv,t),ret[val,h],cost_bps)
                if s["signals"]>=50 and s["mean_net_bps_per_origin"]>best:
                    best=s["mean_net_bps_per_origin"]
                    threshold=t
        raw,p=probability(test)
        actions=decisions(p,threshold) if threshold is not None else np.zeros(len(p),dtype=int)
        if observer is not None:
            observer(h+1,origin[test],p,base,actions,ret[test,h])
        stats.append({"horizon":h+1,"status":"RESEARCH_ONLY","model":name,"threshold":threshold,
                      "validation_brier":val_brier,"validation_baseline_brier":baseline_val_brier,
                      "validation_net_bps_per_origin":best,
                      "brier":float(np.mean((p-y[test])**2)),
                      "raw_brier":float(np.mean((raw-y[test])**2)),
                      "baseline_brier":float(np.mean((base-y[test])**2)),
                      "binary_accuracy":float(np.mean((p>=.5)==y[test])),
                      "majority_accuracy":float(np.mean((base>=.5)==y[test])),
                      "reliability":reliability(p,y[test]),
                      "policy":score(actions,ret[test,h],cost_bps)})
    return {"status":"RESEARCH_ONLY","version":"directional-v1","samples":n,
            "fit_n":int(fit.sum()),"calibration_n":int(cal.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum()),
            "holdout_start":int(c),"cost_bps":cost_bps,"stats":stats,
            "note":"UP versus non-UP probabilities; flat outcomes count as non-UP. Policy accuracy excludes WAIT and counts flats as misses for active signals. Cost is assumed round-trip bps; close-to-close hypothetical overlapping observations, not executable strategy P&L. No live signals or promotion."}
