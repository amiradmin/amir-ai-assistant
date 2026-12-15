"""V8: regime-specific contextual reward learning with matched global comparators."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_residual_v6 import examples,candidates,model,metrics,ACTIONS,STEP
from assistant.kalman_learning import eligible_windows
from assistant.kalman_market_features import groups_with_reason,GROUPS
from assistant.kalman_directional import features,score
from assistant.kalman_multiframe import context_index,lookup
from assistant.kalman_walkforward_v2 import interval,nonoverlap

VERSION="kalman-residual-v8"
from assistant.kalman_regime import classify,REGIMES
MIN_REWARD=150
MIN_VALIDATION=50
WEIGHTS=(.40,.35,.15,.10)

def reward(options,truth,cost):
    """Dimensionless bounded reward. Arrays broadcast over candidate actions."""
    direction=np.sign(options)
    correct=np.where(direction==0,0.,np.where(direction==np.sign(truth),1.,-1.))
    price=1-np.clip(abs(options-truth)/40,0,2)
    magnitude=1-np.clip(abs(abs(options)-abs(truth))/40,0,2)
    net=np.clip((direction*truth-cost*(direction!=0))/40,-1,1)
    return .4*correct+.35*price+.15*magnitude+.1*net

def context_features(primary,contexts):
    indexes={f:context_index(contexts.get(f,[]),step,profile) for f,step,profile in
             (("M5",300,None),("H1",3600,(16,4,10)))}
    result={};coverage={"M5":0,"H1":0}
    for history,_ in eligible_windows(primary,STEP):
        origin=history[-1]["time"]+STEP
        g,_=groups_with_reason(history,STEP,short=True)
        d=features(history,STEP)
        if g is None or d is None:continue
        parts=[d,*[g[k] for k in GROUPS]]
        for f,step in (("M5",300),("H1",3600)):
            v,_=lookup(indexes[f],origin,step)
            # Explicit availability indicator; absent context is never stale-filled.
            if v is not None:coverage[f]+=1
            parts.extend([v if v is not None else np.zeros(10),np.array([float(v is not None)])])
        result[origin]=np.concatenate(parts)
    return result,coverage

def evaluate(primary,contexts,cost=2.):
    extra,coverage=context_features(primary,contexts)
    data=[v for v in examples(primary) if v[0] in extra];n=len(data)
    if n<1000:return {"status":"INSUFFICIENT_DATA","samples":n,"context_available":coverage}
    o,t,x,ref,fixed,adaptive,actual=[np.asarray([v[j] for v in data]) for j in range(7)]
    enhanced=np.array([extra[k] for k in o])
    regime_map={h[-1]["time"]+STEP:classify(h,STEP)["regime"] for h,_ in eligible_windows(primary,STEP)}
    regimes=np.array([regime_map[k] for k in o])
    move=lambda p:10000*(p/ref[:,None]-1)
    base=move(adaptive);truth=move(actual)
    names=("V8_GATED","V8_SPECIALIST_RAW","REGIME_MAJORITY","REGIME_STATIC","V7_RAW","V7_GATED","V6_MATCHED_GATED","STATIC_REWARD","ORIGINAL","ADAPTIVE","RIDGE","RESIDUAL_RIDGE","LOGISTIC","MAJORITY","LAST_PRICE")
    records={k:[] for k in names};folds=[]
    for i in range(5):
        start=int(n*(5+i)/10);end=int(n*(6+i)/10)
        boundary=o[start];stop=o[end] if end<n else t[-1]+1
        cut=o[int(start*.8)];inner=o[int(start*.8*.65)]
        fit=(o<inner)&(t<=inner);rf=(o>=inner)&(o<cut)&(t<=cut)
        val=(o>=cut)&(o<boundary)&(t<=boundary);test=(o>=boundary)&(o<stop)&(t<=stop)
        f={"fold":i+1,"fit_n":int(fit.sum()),"reward_fit_n":int(rf.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum())}
        folds.append(f)
        if min(fit.sum(),rf.sum(),val.sum(),test.sum())<100 or any(len(np.unique(truth[fit,h]>0))<2 for h in range(5)):
            f["status"]="INSUFFICIENT_SPLITS";continue
        residual=np.clip(model().fit(x[fit],(truth-base)[fit]).predict(x),-50,50)
        ridge=np.clip(model().fit(x[fit],truth[fit]).predict(x),-1000,1000)
        options=np.clip(candidates(base,residual),-1000,1000)
        losses=abs(options-truth[:,:,None]);rewards=reward(options,truth[:,:,None],cost)
        z=np.column_stack((x,base));ze=np.column_stack((z,enhanced))
        def learn(features,targets,iterations):
            out=np.empty((n,5),dtype=int)
            for h in range(5):
                scores=np.column_stack([HistGradientBoostingRegressor(max_iter=iterations,max_leaf_nodes=6,min_samples_leaf=40,
                    l2_regularization=10,random_state=42).fit(features[rf],targets[rf,h,a]).predict(features)
                    for a in range(len(ACTIONS))])
                out[:,h]=np.argmax(scores,axis=1)
            return out
        a6=learn(z,-losses,35);a7=learn(ze,rewards,35)
        pick=lambda a:np.take_along_axis(options,a[:,:,None],axis=2)[:,:,0]
        static6=pick(np.tile(np.argmin(losses[val].mean(axis=0),axis=1),(n,1)))
        static7=pick(np.tile(np.argmax(rewards[val].mean(axis=0),axis=1),(n,1)))
        simple={"ORIGINAL":move(fixed),"ADAPTIVE":base,"RIDGE":ridge,"RESIDUAL_RIDGE":options[:,:,8],"LAST_PRICE":np.zeros_like(base)}
        raw6=pick(a6);raw7=pick(a7)
        # Reproduce V6 validation selection on this identical sample/fold.
        comp6={**simple,"STATIC_ACTION":static6}
        best6=[min(comp6,key=lambda k:abs(comp6[k][val,h]-truth[val,h]).mean()) for h in range(5)]
        gated6=np.column_stack([raw6[:,h] if abs(raw6[val,h]-truth[val,h]).mean()<.995*abs(comp6[k][val,h]-truth[val,h]).mean() else comp6[k][:,h] for h,k in enumerate(best6)])
        magnitude=np.maximum(1.,np.median(abs(truth[fit]),axis=0))
        logistic=np.column_stack([np.where(make_pipeline(StandardScaler(),LogisticRegression(C=.1,max_iter=500)).fit(ze[fit],truth[fit,h]>0).predict(ze),1.,-1.)*magnitude[h] for h in range(5)])
        majority=np.broadcast_to(np.where((truth[fit]>0).mean(axis=0)>=.5,1.,-1.)*magnitude,truth.shape)
        comp={**simple,"V6_MATCHED_GATED":gated6,"STATIC_REWARD":static7,"LOGISTIC":logistic,"MAJORITY":majority}
        # Reward is primary. A learned correction also needs direction improvement
        # and a price-error guardrail on validation, never on test.
        best=[max(comp,key=lambda k:reward(comp[k][val,h],truth[val,h],cost).mean()) for h in range(5)]
        enabled=[]
        for h,k in enumerate(best):
            v=raw7[val,h];y=truth[val,h];b=comp[k][val,h]
            enabled.append(bool(reward(v,y,cost).mean()>reward(b,y,cost).mean()+.005
                and (np.sign(v)==np.sign(y)).mean()>(np.sign(b)==np.sign(y)).mean()
                and abs(v-y).mean()<=1.05*abs(y).mean()))
        gated=np.column_stack([raw7[:,h] if enabled[h] else comp[k][:,h] for h,k in enumerate(best)])
        # Fit local experts only on the separate reward-fitting partition.
        specialist=raw7.copy()
        local_static=static7.copy()
        local_majority=majority.copy()
        selected=gated.copy()
        regime_details={}
        for regime in REGIMES:
            mask=regimes==regime
            rr=rf&mask;vv=val&mask;ff=fit&mask
            detail={"reward_fit_n":int(rr.sum()),"validation_n":int(vv.sum()),
                    "fit_n":int(ff.sum()),"test_n":int((test&mask).sum()),"horizons":[]}
            regime_details[regime]=detail
            if ff.sum()>=MIN_REWARD:
                local_mag=np.maximum(1.,np.median(abs(truth[ff]),axis=0))
                local_majority[mask]=np.where((truth[ff]>0).mean(axis=0)>=.5,1.,-1.)*local_mag
            if rr.sum()>=MIN_REWARD:
                local_actions=np.argmax(rewards[rr].mean(axis=0),axis=1)
                local_static[mask]=options[mask][:,np.arange(5),local_actions]
                for h in range(5):
                    estimates=np.column_stack([HistGradientBoostingRegressor(max_iter=25,max_leaf_nodes=4,
                        min_samples_leaf=30,l2_regularization=15,random_state=42).fit(ze[rr],rewards[rr,h,a]).predict(ze[mask])
                        for a in range(len(ACTIONS))])
                    aa=np.argmax(estimates,axis=1)
                    specialist[mask,h]=options[mask,h,:][np.arange(mask.sum()),aa]
            for h in range(5):
                row={"horizon":h+1,"selected":"V7_GATED","eligible":bool(rr.sum()>=MIN_REWARD and vv.sum()>=MIN_VALIDATION)}
                if vv.sum()>=MIN_VALIDATION:
                    y=truth[vv,h]
                    choices={"V7_GATED":gated,"REGIME_MAJORITY":local_majority,"REGIME_STATIC":local_static,
                             "V6_MATCHED_GATED":gated6,"LAST_PRICE":simple["LAST_PRICE"]}
                    g=gated[vv,h]
                    def acceptable(p):
                        return ((np.sign(p)==np.sign(y)).mean()>=(np.sign(g)==np.sign(y)).mean()
                                and abs(p-y).mean()<=1.05*abs(y).mean())
                    best_name="V7_GATED";best_value=float(reward(g,y,cost).mean())
                    for name,arr in choices.items():
                        p=arr[vv,h];value=float(reward(p,y,cost).mean())
                        if acceptable(p) and value>best_value+.005:
                            best_name=name;best_value=value
                    p=specialist[vv,h];value=float(reward(p,y,cost).mean())
                    if row["eligible"] and acceptable(p) and value>best_value+.005:
                        best_name="SPECIALIST";best_value=value
                    chosen=specialist if best_name=="SPECIALIST" else choices[best_name]
                    selected[mask,h]=chosen[mask,h]
                    row.update(selected=best_name,validation_reward=best_value,
                               specialist_validation_reward=value)
                detail["horizons"].append(row)
        f["regimes"]=regime_details
        preds={"V8_GATED":selected,"V8_SPECIALIST_RAW":specialist,
               "REGIME_MAJORITY":local_majority,"REGIME_STATIC":local_static,
               "V7_RAW":raw7,"V7_GATED":gated,**comp}
        f.update(status="RESEARCH_ONLY",enabled=enabled,fallback=best,
                 action_counts=[np.bincount(a7[test,h],minlength=len(ACTIONS)).tolist() for h in range(5)],
                 validation_reward_raw=reward(raw7[val],truth[val],cost).mean(axis=0).tolist(),
                 validation_reward_best=[float(reward(comp[k][val,h],truth[val,h],cost).mean()) for h,k in enumerate(best)])
        for k,p in preds.items():records[k].append((o[test],p[test],truth[test],ref[test],regimes[test]))
    summary={};comparisons={}
    for k,rows in records.items():
        if not rows:continue
        origins,p,y,r=[np.concatenate([v[j] for v in rows]) for j in range(4)]
        m=metrics(r[:,None]*(1+p/10000),r[:,None]*(1+y/10000),r)
        for h,v in enumerate(m["horizons"]):
            a=nonoverlap(origins,np.sign(p[:,h]).astype(int),h+1,STEP)
            v.update(reward=float(reward(p[:,h],y[:,h],cost).mean()),nonoverlap=score(a,y[:,h],cost))
        labels=np.concatenate([v[4] for v in rows])
        m["regimes"]={}
        for regime in REGIMES:
            mask=labels==regime
            if not mask.any():continue
            local=metrics(r[mask,None]*(1+p[mask]/10000),r[mask,None]*(1+y[mask]/10000),r[mask])
            for h,v in enumerate(local["horizons"]):
                # Apply non-overlap globally before subsetting by regime.
                a=nonoverlap(origins,np.sign(p[:,h]).astype(int),h+1,STEP)
                v.update(nonoverlap=score(a[mask],y[mask,h],cost),
                         reward=float(reward(p[mask,h],y[mask,h],cost).mean()))
            m["regimes"][regime]=local
        summary[k]=m
    if records["V8_GATED"]:
        origins,p,y,r=[np.concatenate([v[j] for v in records["V8_GATED"]]) for j in range(4)]
        for k in names[2:]:
            q=np.concatenate([v[1] for v in records[k]])
            dr=reward(p,y,cost)-reward(q,y,cost)
            dd=(np.sign(p)==np.sign(y)).astype(float)-(np.sign(q)==np.sign(y)).astype(float)
            comparisons[k]={"reward_difference":dr.mean(axis=0).tolist(),"direction_difference":dd.mean(axis=0).tolist(),
                "mae_difference_bps":(abs(p-y)-abs(q-y)).mean(axis=0).tolist(),
                "direction_75m_interval":interval(dd[:,4],origins,STEP)}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"context_available":coverage,"cost_bps":cost,
            "actions":list(ACTIONS),"weights":list(WEIGHTS),"minimum_reward_fit":MIN_REWARD,"minimum_validation":MIN_VALIDATION,"folds":folds,"summary":summary,"comparisons":comparisons,
            "note":"Full-information contextual bandit. V6 and V7 are refitted on identical origins and folds. Regime specialists require 150 reward-fit and 50 validation origins; otherwise global fallback or validated simpler regime policy. The 5% price guardrail applies to replacement policies on validation only, not the global fallback or test. Specialist raw uses global raw when training is insufficient. Regime majority falls back to global majority below minimum fit. Nonoverlap applied globally per horizon before subgroup reporting. Reused history, no live promotion."}
