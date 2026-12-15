"""V6: full-information contextual bandit for horizon-specific residual correction.

The market outcome does not depend on our forecast action. Every action can
therefore be scored after its target closes, without simulated exploration.
This is contextual reward learning, not sequential DQN or live trading.
"""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_learning import eligible_windows,extract_features
from assistant.kalman import estimate_trend
from assistant.kalman_bandit import project
from assistant.kalman_walkforward_v2 import interval

VERSION="kalman-residual-v6"
ACTIONS=("UNCHANGED","HALF_MOVE","FLAT","REVERSE_HALF","UP_5","DOWN_5","UP_10","DOWN_10","RESIDUAL_RIDGE","HALF_RESIDUAL_RIDGE")
BASELINES=("ORIGINAL","ADAPTIVE","RIDGE","LAST_PRICE","RESIDUAL_RIDGE")
STEP=900

def examples(bars):
    for history,future in eligible_windows(bars,STEP):
        x=extract_features(history,STEP)
        if x is None or not np.isfinite(x).all():continue
        ref=history[-1]["close"]
        fixed=project(estimate_trend(history,STEP)[-1])
        adaptive=project(estimate_trend(history,STEP,adaptive_noise=True)[-1])
        actual=np.array([v["close"] for v in future])
        if not all(np.isfinite(v).all() and (v>0).all() for v in (fixed,adaptive,actual)):continue
        yield history[-1]["time"]+STEP,future[-1]["time"]+STEP,x,ref,fixed,adaptive,actual

def candidates(base,residual):
    """Inputs and outputs are origin-relative basis points, shape (n,5,A)."""
    return np.stack((base,.5*base,np.zeros_like(base),-.5*base,
        base+5,base-5,base+10,base-10,base+residual,base+.5*residual),axis=2)

def model():
    return make_pipeline(StandardScaler(),Ridge(alpha=1000))

def metrics(pred,truth,ref):
    err=abs(pred-truth)
    active=pred!=ref[:,None]
    hit=np.sign(pred-ref[:,None])==np.sign(truth-ref[:,None])
    result=[]
    for h in range(5):
        a=active[:,h];v=hit[:,h]
        result.append({"horizon":h+1,"n":len(ref),"mae":float(err[:,h].mean()),
            "mae_bps":float(np.mean(10000*err[:,h]/ref)),
            "direction_accuracy":float(v.mean()),"coverage":float(a.mean()),
            "active_accuracy":float(v[a].mean()) if a.any() else None})
    return {"n":len(ref),"mae_bps":float(np.mean(10000*err/ref[:,None])),
        "mae":float(err.mean()),"horizons":result}

def evaluate(bars):
    data=list(examples(bars));n=len(data)
    if n<1000:return {"status":"INSUFFICIENT_DATA","samples":n,"minimum":1000}
    o,t,x,ref,fixed,adaptive,actual=[np.asarray([v[j] for v in data]) for j in range(7)]
    move=lambda p:10000*(p/ref[:,None]-1)
    base=move(adaptive);truth=move(actual)
    names=("V6_RAW","V6_GATED","STATIC_ACTION",*BASELINES)
    records={k:[] for k in names};folds=[]
    for i in range(5):
        start=int(n*(5+i)/10);end=int(n*(6+i)/10)
        boundary=o[start];stop=o[end] if end<n else t[-1]+1
        cut=o[int(start*.8)]
        # Separate residual-model fitting and reward-model fitting. The reward
        # model never sees in-sample predictions from its residual candidate.
        inner=o[int(start*.8*.65)]
        fit=(o<inner)&(t<=inner)
        reward_fit=(o>=inner)&(o<cut)&(t<=cut)
        val=(o>=cut)&(o<boundary)&(t<=boundary)
        test=(o>=boundary)&(o<stop)&(t<=stop)
        f={"fold":i+1,"fit_n":int(fit.sum()),"reward_fit_n":int(reward_fit.sum()),
           "validation_n":int(val.sum()),"test_n":int(test.sum())}
        folds.append(f)
        if min(fit.sum(),reward_fit.sum(),val.sum(),test.sum())<100:
            f["status"]="INSUFFICIENT_SPLITS";continue
        residual_model=model().fit(x[fit],(truth-base)[fit])
        ridge=model().fit(x[fit],truth[fit])
        residual=np.clip(residual_model.predict(x),-50,50)
        options=np.clip(candidates(base,residual),-1000,1000)
        # Negative absolute error is the reward, separately for each horizon.
        losses=abs(options-truth[:,:,None])
        z=np.column_stack((x,base))
        def pick(mask):
            return np.column_stack([np.argmin(np.column_stack([m.predict(z[mask]) for m in models[h]]),axis=1) for h in range(5)])
        models=[[HistGradientBoostingRegressor(max_iter=35,max_leaf_nodes=6,min_samples_leaf=40,
                  l2_regularization=10,random_state=42).fit(z[reward_fit],losses[reward_fit,h,a])
                 for a in range(len(ACTIONS))] for h in range(5)]
        va=pick(val);ta=pick(test)
        take=lambda mask,a:np.take_along_axis(options[mask],a[:,:,None],axis=2)[:,:,0]
        vraw=take(val,va);traw=take(test,ta)
        static=np.argmin(losses[val].mean(axis=0),axis=1)
        vs=np.take_along_axis(options[val],np.broadcast_to(static[None,:,None],(val.sum(),5,1)),axis=2)[:,:,0]
        ts=np.take_along_axis(options[test],np.broadcast_to(static[None,:,None],(test.sum(),5,1)),axis=2)[:,:,0]
        def comparators(mask):
            return {"ORIGINAL":move(fixed)[mask],"ADAPTIVE":base[mask],
               "RIDGE":np.clip(ridge.predict(x[mask]),-1000,1000),
               "LAST_PRICE":np.zeros_like(base[mask]),"RESIDUAL_RIDGE":options[mask,:,8],
               "STATIC_ACTION":vs if mask is val else ts}
        vc=comparators(val);tc=comparators(test)
        errors={k:abs(p-truth[val]).mean(axis=0) for k,p in vc.items()}
        best_names=[min(errors,key=lambda k:errors[k][h]) for h in range(5)]
        raw_loss=abs(vraw-truth[val]).mean(axis=0)
        enabled=[bool(raw_loss[h]<.995*errors[k][h]) for h,k in enumerate(best_names)]
        gated=np.column_stack([traw[:,h] if enabled[h] else tc[k][:,h] for h,k in enumerate(best_names)])
        predictions={"V6_RAW":traw,"V6_GATED":gated,**tc}
        f.update(status="RESEARCH_ONLY",enabled=enabled,fallback=best_names,
                 static_actions=[ACTIONS[a] for a in static],validation_raw_mae_bps=raw_loss.tolist(),
                 validation_best_mae_bps=[float(errors[k][h]) for h,k in enumerate(best_names)],
                 action_counts=[np.bincount(ta[:,h],minlength=len(ACTIONS)).tolist() for h in range(5)],models={})
        for name,p in predictions.items():
            prices=ref[test,None]*(1+p/10000)
            records[name].append((o[test],prices,actual[test],ref[test]))
            f["models"][name]=metrics(prices,actual[test],ref[test])
    summary={};comparisons={}
    for name,rows in records.items():
        if rows:
            origins,p,a,r=[np.concatenate([v[j] for v in rows]) for j in range(4)]
            summary[name]=metrics(p,a,r)
    if records["V6_GATED"]:
        origins,p,a,r=[np.concatenate([v[j] for v in records["V6_GATED"]]) for j in range(4)]
        for name in BASELINES:
            other=np.concatenate([v[1] for v in records[name]])
            delta=10000*(abs(p-a)-abs(other-a))/r[:,None]
            comparisons[name]={"mean_loss_difference_bps":float(delta.mean()),
              "interval":interval(delta.mean(axis=1),origins,STEP),
              "horizon_loss_difference_bps":delta.mean(axis=0).tolist()}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"actions":list(ACTIONS),
        "folds":folds,"summary":summary,"comparisons":comparisons,
        "note":"Full-information contextual bandit, not sequential DQN. Separate residual fit, reward fit, validation and purged test. Gate requires 0.5% validation MAE improvement per horizon over all listed comparators including static action; otherwise uses validation-best comparator. No live promotion. Reused history is exploratory; overlapping targets and unadjusted block intervals are not proof of trading edge."}
