"""Frozen 75-minute directional shadow cohort. No order execution."""
import numpy as np
from assistant.kalman_directional_v2 import candidates,labels,brier,log_features,policy
from assistant.kalman_feature_selection import checked_blocks,configurations,fit_variant
from assistant.kalman_walkforward_v2 import build_samples,nonoverlap
from assistant.kalman_directional import features,score
from assistant.kalman_market_features import groups_with_reason,GROUPS
from assistant.kalman_multiframe import context_index,lookup
from assistant.kalman_ensemble import validation_weights,agreed_actions

EXPERIMENT="ADAPTIVE_M5_H1"
COST=2.
MARGIN=1.
HORIZON=5
VERSION="direction-shadow-v1"
MEMBERS=("LOGISTIC","GRADIENT_BOOSTING","XGBOOST","LIGHTGBM")
NAMES=("XGBOOST_FULL","XGBOOST_SELECTED","LIGHTGBM_FULL","LIGHTGBM_SELECTED","WEIGHTED","CONSENSUS")

def train(primary,contexts):
    data=build_samples(primary,contexts,EXPERIMENT)
    rows=[r for r in data if r[3] is not None]
    if len(rows)<2000:
        return None
    o=np.array([r[0] for r in rows]); t=np.array([r[1] for r in rows])
    x=np.array([r[3] for r in rows]); r=np.array([v[4][4] for v in rows]); y=labels(r,COST+MARGIN)
    a,b=o[int(len(o)*.6)],o[int(len(o)*.8)]
    fit=(o<a)&(t<=a); cal=(o>=a)&(o<b)&(t<=b); val=o>=b
    if min(fit.sum(),cal.sum(),val.sum())<100 or min(np.bincount(y[fit],minlength=3))<10 or min(np.bincount(y[cal],minlength=3))<10:
        return None
    models,missing=candidates()
    if missing:
        raise RuntimeError("Missing classifiers: "+",".join(missing))
    blocks=checked_blocks(EXPERIMENT,x.shape[1])
    variants=configurations(blocks)
    prior=np.bincount(y[fit],minlength=3)/fit.sum()
    means=np.array([r[fit & (y==j)].mean() for j in range(3)])
    base=float(brier(np.tile(prior,(val.sum(),1)),y[val]).mean())
    fitted={}; pv={}; selected={}
    for name,model in models:
        full=list(range(x.shape[1]))
        vb,m,calibrator,p=fit_variant(model,x,y,fit,cal,val,full)
        fitted[name]=(full,m,calibrator); pv[name]=p
        if name in ("XGBOOST","LIGHTGBM"):
            best=(vb,"FULL",full,m,calibrator,p)
            for key,groups in variants.items():
                if key=="FULL": continue
                cols=[j for k in groups for j in range(*blocks[k])]
                loss,mm,cc,pp=fit_variant(model,x,y,fit,cal,val,cols)
                if loss<best[0]: best=(loss,key,cols,mm,cc,pp)
            if best[0]>=vb-.0005: best=(vb,"FULL",full,m,calibrator,p)
            _,key,cols,mm,cc,pp=best
            fitted[name+"_SELECTED"]=(cols,mm,cc); pv[name+"_SELECTED"]=pp
            selected[name]=key
    members=np.array([pv[k] for k in MEMBERS])
    weights=validation_weights(members,y[val])
    weighted=np.einsum("m,mnc->nc",weights,members)
    policies={"XGBOOST_FULL":pv["XGBOOST"],"XGBOOST_SELECTED":pv["XGBOOST_SELECTED"],
              "LIGHTGBM_FULL":pv["LIGHTGBM"],"LIGHTGBM_SELECTED":pv["LIGHTGBM_SELECTED"],
              "WEIGHTED":weighted,"CONSENSUS":weighted}
    thresholds={}
    for name,p in policies.items():
        threshold=None; best=0.
        if float(brier(p,y[val]).mean())<base:
            for q in (.40,.45,.50,.55,.60,.65,.70,.75,.80):
                act=agreed_actions(p,members,means,COST,q,.75 if name=="CONSENSUS" else 0.)
                s=score(nonoverlap(o[val],act,HORIZON,900),r[val],COST)
                if s["signals"]>=30 and s["mean_net_bps_per_origin"]>best:
                    best=s["mean_net_bps_per_origin"]; threshold=q
        thresholds[name]=threshold
    return {"version":VERSION,"target_end":int(t.max()),"samples":len(rows),"width":x.shape[1],
            "models":fitted,"weights":weights,"means":means,"prior":prior,"thresholds":thresholds,"selected":selected}

def live_features(primary,contexts,origin):
    # All inputs must be closed, live verified and contiguous; no inferred gaps.
    tail=[]
    for b in primary:
        if b["time"]+900>origin: continue
        if b["source"]!="ea_utc":
            tail=[]; continue
        if tail and b["time"]-tail[-1]["time"]!=900: tail=[]
        tail.append(b)
    if not tail or tail[-1]["time"]+900!=origin: return None
    x=features(tail,900); g,_=groups_with_reason(tail,900,short=True)
    if x is None or g is None: return None
    extra=[]
    for frame,step,profile in (("M5",300,None),("H1",3600,(16,4,10))):
        bars=[b for b in contexts[frame] if b["time"]+step<=origin]
        # Preserve source breaks instead of filtering away intervening candles.
        v,_=lookup(context_index(bars,step,profile),origin,step)
        minimum=16 if frame=="H1" else 40
        if v is None or len(bars)<minimum or any(b["source"]!="ea_utc" for b in bars[-minimum:]): return None
        extra.append(v)
    return np.concatenate([x]+[g[k] for k in GROUPS]+extra),tail[-1]["close"]

def predict(bundle,x):
    if len(x)!=bundle["width"] or not np.isfinite(x).all(): return None
    ps={}
    for name,(cols,model,calibrator) in bundle["models"].items():
        ps[name]=calibrator.predict_proba(log_features(model.predict_proba(x[None,cols])))[0]
    members=np.array([ps[k] for k in MEMBERS])[:,None,:]
    weighted=np.einsum("m,mnc->nc",bundle["weights"],members)[0]
    probs={"XGBOOST_FULL":ps["XGBOOST"],"XGBOOST_SELECTED":ps["XGBOOST_SELECTED"],
           "LIGHTGBM_FULL":ps["LIGHTGBM"],"LIGHTGBM_SELECTED":ps["LIGHTGBM_SELECTED"],"WEIGHTED":weighted,"CONSENSUS":weighted}
    result={}
    for name,p in probs.items():
        q=bundle["thresholds"][name]
        action=int(agreed_actions(p[None,:],members,bundle["means"],COST,q,.75 if name=="CONSENSUS" else 0.)[0]) if q is not None else 0
        result[name]={"probabilities":p.tolist(),"action":action,"expected_bps":float(p@bundle["means"])}
    return result
