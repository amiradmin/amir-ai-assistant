"""V7: multi-objective contextual reward learning, not sequential DQN."""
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

VERSION="kalman-residual-v7"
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
    move=lambda p:10000*(p/ref[:,None]-1)
    base=move(adaptive);truth=move(actual)
    names=("V7_RAW","V7_GATED","V6_MATCHED_GATED","STATIC_REWARD","ORIGINAL","ADAPTIVE","RIDGE","RESIDUAL_RIDGE","LOGISTIC","MAJORITY","LAST_PRICE")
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
        preds={"V7_RAW":raw7,"V7_GATED":gated,**comp}
        f.update(status="RESEARCH_ONLY",enabled=enabled,fallback=best,
                 action_counts=[np.bincount(a7[test,h],minlength=len(ACTIONS)).tolist() for h in range(5)],
                 validation_reward_raw=reward(raw7[val],truth[val],cost).mean(axis=0).tolist(),
                 validation_reward_best=[float(reward(comp[k][val,h],truth[val,h],cost).mean()) for h,k in enumerate(best)])
        for k,p in preds.items():records[k].append((o[test],p[test],truth[test],ref[test]))
    summary={};comparisons={}
    for k,rows in records.items():
        if not rows:continue
        origins,p,y,r=[np.concatenate([v[j] for v in rows]) for j in range(4)]
        m=metrics(r[:,None]*(1+p/10000),r[:,None]*(1+y/10000),r)
        for h,v in enumerate(m["horizons"]):
            a=nonoverlap(origins,np.sign(p[:,h]).astype(int),h+1,STEP)
            v.update(reward=float(reward(p[:,h],y[:,h],cost).mean()),nonoverlap=score(a,y[:,h],cost))
        summary[k]=m
    if records["V7_GATED"]:
        origins,p,y,r=[np.concatenate([v[j] for v in records["V7_GATED"]]) for j in range(4)]
        for k in names[2:]:
            q=np.concatenate([v[1] for v in records[k]])
            dr=reward(p,y,cost)-reward(q,y,cost)
            dd=(np.sign(p)==np.sign(y)).astype(float)-(np.sign(q)==np.sign(y)).astype(float)
            comparisons[k]={"reward_difference":dr.mean(axis=0).tolist(),"direction_difference":dd.mean(axis=0).tolist(),
                "mae_difference_bps":(abs(p-y)-abs(q-y)).mean(axis=0).tolist(),
                "direction_75m_interval":interval(dd[:,4],origins,STEP)}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"context_available":coverage,"cost_bps":cost,
            "actions":list(ACTIONS),"weights":list(WEIGHTS),"folds":folds,"summary":summary,"comparisons":comparisons,
            "note":"Full-information contextual bandit. V6 is refitted on identical origins and folds. OHLCV, regime and closed M5/H1 context with explicit missing flags. Fixed bounded reward scales; direction accuracy includes flat predictions, active accuracy and coverage are separate. Nonoverlapping close-to-close hypothetical outcomes are not fills. Reused history, no live promotion."}
