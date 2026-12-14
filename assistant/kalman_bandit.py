"""Contextual-bandit Kalman parameter research (full-information replay, not DQN)."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from assistant.kalman import estimate_trend
from assistant.kalman_learning import eligible_windows,extract_features
from assistant.kalman_walkforward_v2 import interval
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# Only relative Q/R matters for point estimates when initial covariance scales with R.
# Keep R fixed and vary Q over a bounded, predeclared action set.
ACTIONS=(1e-10,1e-9,1e-8,1e-7,1e-6)
DEFAULT=2
R=1e-6
VERSION="kalman-bandit-v1"

def project(k):
    return k["filtered_price"]*(1+np.arange(1,6)*k["slope_bps_per_bar"]/10000)

def samples(bars,step):
    for history,future in eligible_windows(bars,step):
        x=extract_features(history,step)
        if x is None or not np.isfinite(x).all(): continue
        ref=history[-1]["close"]
        fixed=np.array([project(estimate_trend(history,step,process_variance=q,measurement_variance=R)[-1]) for q in ACTIONS])
        adaptive=project(estimate_trend(history,step,adaptive_noise=True)[-1])
        actual=np.array([b["close"] for b in future])
        if not np.isfinite(fixed).all() or not np.isfinite(adaptive).all() or np.any(fixed<=0) or np.any(adaptive<=0): continue
        yield history[-1]["time"]+step,future[-1]["time"]+step,x,ref,fixed,adaptive,actual

def choose(models,x):
    return np.argmin(np.column_stack([m.predict(x) for m in models]),axis=1)

def evaluate(bars,step=900):
    data=list(samples(bars,step)); n=len(data)
    if n<1000: return {"status":"INSUFFICIENT_DATA","samples":n,"minimum":1000}
    o,t,x,ref,p,adaptive,actual=[np.asarray([v[j] for v in data]) for j in range(7)]
    loss=10000*np.mean(np.abs(p-actual[:,None,:])/ref[:,None,None],axis=2)
    names=("BANDIT","FIXED","ADAPTIVE","STATIC_BEST","RIDGE","LAST_PRICE")
    records={k:[] for k in names}; folds=[]
    # Five expanding test blocks in the last half. Fit/validation/test purged
    # at boundaries for all five future targets.
    for i in range(5):
        start=int(n*(5+i)/10); end=int(n*(6+i)/10)
        boundary=o[start]; stop=o[end] if end<n else t[-1]+1
        cut=o[int(start*.8)]
        fit=(o<cut)&(t<=cut); val=(o>=cut)&(o<boundary)&(t<=boundary)
        test=(o>=boundary)&(o<stop)&(t<=stop)
        f={"fold":i+1,"fit_n":int(fit.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum()),
           "test_start":int(boundary),"test_end":int(stop)}
        folds.append(f)
        if min(fit.sum(),val.sum(),test.sum())<50:
            f["status"]="INSUFFICIENT_SPLITS"; continue
        # Counterfactual reward of every Q action is observable after target close.
        # Fit expected loss per action with training outcomes only.
        models=[HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=8,min_samples_leaf=40,
                l2_regularization=10,random_state=42).fit(x[fit],loss[fit,j]) for j in range(len(ACTIONS))]
        static=int(np.argmin(loss[val].mean(axis=0)))
        val_actions=choose(models,x[val])
        val_loss=float(loss[val][np.arange(val.sum()),val_actions].mean())
        static_loss=float(loss[val,static].mean())
        # Fall back to the validation-selected constant if the learned policy
        # does not improve mean validation loss by at least 0.5%.
        enabled=val_loss<.995*static_loss
        actions=choose(models,x[test]) if enabled else np.full(test.sum(),static,dtype=int)
        # Separate matched Ridge comparator, fixed alpha; not the existing live Ridge.
        target=10000*np.log(actual/ref[:,None])
        ridge=make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x[fit],target[fit])
        ridge_prices=ref[test,None]*np.exp(np.clip(ridge.predict(x[test]),-1000,1000)/10000)
        preds={"BANDIT":p[test][np.arange(test.sum()),actions],"FIXED":p[test,DEFAULT],
               "ADAPTIVE":adaptive[test],"STATIC_BEST":p[test,static],"RIDGE":ridge_prices,
               "LAST_PRICE":np.repeat(ref[test,None],5,axis=1)}
        f.update({"status":"RESEARCH_ONLY","learned_policy_enabled":bool(enabled),"static_action":static,
                  "validation_bandit_loss_bps":val_loss,"validation_static_loss_bps":static_loss,
                  "action_counts":np.bincount(actions,minlength=len(ACTIONS)).tolist(),"models":{}})
        for name,pred in preds.items():
            error=abs(pred-actual[test])
            normalized=10000*error/ref[test,None]
            hit=np.sign(pred-ref[test,None])==np.sign(actual[test]-ref[test,None])
            records[name].append((o[test],error,normalized,hit))
            f["models"][name]={"mae_bps":float(normalized.mean()),"mae":float(error.mean()),
                               "direction_accuracy":float(hit.mean())}
    summary={}
    for name,rows in records.items():
        if not rows: continue
        origins,error,normalized,hit=[np.concatenate([v[j] for v in rows]) for j in range(4)]
        summary[name]={"n":len(origins),"mae":float(error.mean()),"mae_bps":float(normalized.mean()),
                       "horizons":[{"horizon":h+1,"mae":float(error[:,h].mean()),
                                    "mae_bps":float(normalized[:,h].mean()),"direction_accuracy":float(hit[:,h].mean())} for h in range(5)]}
    comparisons={}
    if records["BANDIT"]:
        origins=np.concatenate([v[0] for v in records["BANDIT"]])
        bandit=np.concatenate([v[2] for v in records["BANDIT"]]).mean(axis=1)
        for name in names[1:]:
            delta=bandit-np.concatenate([v[2] for v in records[name]]).mean(axis=1)
            comparisons[name]={"mean_loss_difference_bps":float(delta.mean()),"interval":interval(delta,origins,step)}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"actions":[{"id":j,"q":q,"r":R} for j,q in enumerate(ACTIONS)],
            "folds":folds,"summary":summary,"comparisons":comparisons,
            "note":"Full-information contextual bandit: supervised expected-loss estimation for each replayable action. Reward is negative five-horizon mean absolute error in basis points. No sequential state control, online exploration, DQN, switching penalty or live promotion. Each action refilters the same past window; the Ridge comparator is a separately fitted matched research model. Validation fallback is included in BANDIT results. Reused historical periods are exploratory; block intervals are unadjusted."}
