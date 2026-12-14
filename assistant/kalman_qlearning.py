"""Sequential tabular Q learning for Kalman process-noise control, research only."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_bandit import ACTIONS,DEFAULT,R,samples,choose
from assistant.kalman_walkforward_v2 import interval

VERSION="kalman-qlearning-v2"
PENALTY=.15 # bps per action-index step
GAMMA=.95
ALPHA=.08

class Filter:
    def __init__(self,z):
        self.level=z; self.slope=0.; self.a=R; self.b=0.; self.d=R
        self.innovation=0.
    def update(self,z,action):
        q=ACTIONS[action]
        ap=self.a+2*self.b+self.d+q/3
        bp=self.b+self.d+q/2
        dp=self.d+q
        self.level+=self.slope
        self.innovation=z-self.level
        s=ap+R
        self.level+=ap/s*self.innovation
        self.slope+=bp/s*self.innovation
        self.a,self.b,self.d=ap*R/s,bp*R/s,max(0.,dp-bp*bp/s)
    def forecast(self):
        return np.exp(self.level)*(1+np.arange(1,6)*self.slope)

def state(f,vol,previous,matured):
    # Predeclared bins in basis points. State is observed BEFORE action/update.
    return (int(np.digitize(vol,[2,5,10,20])),
            int(np.digitize(f.slope*10000,[-4,-1,1,4])),
            int(np.digitize(abs(f.innovation)*10000,[2,8,20])),
            previous,int(np.digitize(matured,[10,30,60])))

def replay(bars,step,table,lo,hi,learn=False,seed=42,epsilon=.1,constant=None):
    """Delayed TD(0): settle each transition only when its five targets close.
    Before lo, warm up with default Q; reset state and pending rewards at gaps.
    Validation/test run frozen, with no training or lookahead at selection.
    """
    rng=np.random.default_rng(seed)
    f=None; previous=DEFAULT; last=None; source=None; count=0
    history=[]; pending=[]; matured=0.; results={}; updates=0
    for b in bars:
        origin=b["time"]+step
        if origin>hi: break
        if b.get("source") not in ("ea_utc","historical_csv") or not np.isfinite(b["close"]) or b["close"]<=0:
            f=None; pending=[]; last=None; continue
        z=float(np.log(b["close"]))
        if f is None or b["time"]-last!=step or source!=b["source"]:
            f=Filter(z); previous=DEFAULT; count=1; history=[z]; pending=[]; matured=0.
            last=b["time"]; source=b["source"]; continue
        last=b["time"]; source=b["source"]; count+=1
        history.append(z); history=history[-21:]
        vol=float(np.std(np.diff(history))*10000)
        # Observe matured outcomes before choosing the current action.
        for item in pending:
            item["actual"].append(b["close"])
        ready=[v for v in pending if len(v["actual"])==5]
        pending=[v for v in pending if len(v["actual"])<5]
        for item in ready:
            loss=float(10000*np.mean(abs(item["pred"]-np.array(item["actual"]))/item["ref"]))
            matured=loss
            if learn and item.get("next") is not None:
                # One-step Bellman target with delayed reward; successor state
                # was captured at the actual next decision, not at maturity.
                old=table.setdefault(item["state"],np.zeros(len(ACTIONS)))
                successor=table.get(item["next"],np.zeros(len(ACTIONS)))
                reward=-loss-PENALTY*abs(item["action"]-item["previous"])
                a=item["action"]
                old[a]+=ALPHA*(reward+GAMMA*float(successor.max())-old[a])
                updates+=1
        s=state(f,vol,previous,matured)
        for item in pending:
            if item.get("next") is None: item["next"]=s
        active=lo<=origin<hi and count>=40
        if not active: action=DEFAULT
        elif constant is not None: action=constant
        elif learn and rng.random()<epsilon: action=int(rng.integers(len(ACTIONS)))
        else:
            values=table.get(s)
            action=DEFAULT if values is None else int(np.argmax(values))
        f.update(z,action)
        if active and origin+5*step<=hi:
            pred=f.forecast()
            if np.isfinite(pred).all() and np.all(pred>0):
                results[origin]=(pred,action,previous)
                pending.append({"state":s,"action":action,"previous":previous,"ref":b["close"],
                                "pred":pred,"actual":[],"next":None})
        previous=action
    return results,updates

def evaluate(bars,step=900):
    data=list(samples(bars,step)); n=len(data)
    if n<1000: return {"status":"INSUFFICIENT_DATA","samples":n}
    o,t,x,ref,p,adaptive,actual=[np.asarray([v[j] for v in data]) for j in range(7)]
    loss=10000*np.mean(abs(p-actual[:,None,:])/ref[:,None,None],axis=2)
    names=("Q_LEARNING","BANDIT_V1","FIXED","ADAPTIVE","STATIC_BEST","RIDGE","LAST_PRICE")
    records={k:[] for k in names}; folds=[]
    for i in range(5):
        start=int(n*(5+i)/10); end=int(n*(6+i)/10)
        boundary=int(o[start]); stop=int(o[end]) if end<n else int(t[-1])+1
        cut=int(o[int(start*.8)])
        fit=(o<cut)&(t<=cut); val=(o>=cut)&(o<boundary)&(t<=boundary)
        test=(o>=boundary)&(o<stop)&(t<=stop)
        f={"fold":i+1,"fit_n":int(fit.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum())}
        folds.append(f)
        if min(fit.sum(),val.sum(),test.sum())<50:
            f["status"]="INSUFFICIENT_SPLITS"; continue
        table={}; updates=0
        for epoch in range(12):
            _,u=replay(bars,step,table,int(o[0]),cut,True,42+epoch,max(.1,.4-.025*epoch))
            updates+=u
        val_pred,_=replay(bars,step,table,cut,boundary)
        static=int(np.argmin(loss[val].mean(axis=0)))
        val_idx=np.flatnonzero(val)
        v=np.array([val_pred.get(int(o[j]),(p[j,static],static,static))[0] for j in val_idx])
        vloss=float((10000*abs(v-actual[val])/ref[val,None]).mean())
        static_loss=float(loss[val,static].mean())
        enabled=vloss<.995*static_loss
        test_pred,_=replay(bars,step,table,boundary,stop)
        idx=np.flatnonzero(test)
        chosen=[test_pred.get(int(o[j]),(p[j,static],static,static)) if enabled else (p[j,static],static,static) for j in idx]
        seq=np.array([v[0] for v in chosen]); actions=np.array([v[1] for v in chosen])
        bandits=[HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=8,min_samples_leaf=40,
                 l2_regularization=10,random_state=42).fit(x[fit],loss[fit,j]) for j in range(len(ACTIONS))]
        va=choose(bandits,x[val])
        ba=choose(bandits,x[test]) if loss[val][np.arange(val.sum()),va].mean()<.995*static_loss else np.full(test.sum(),static,dtype=int)
        target=10000*np.log(actual/ref[:,None])
        ridge=make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x[fit],target[fit])
        preds={"Q_LEARNING":seq,"BANDIT_V1":p[test][np.arange(test.sum()),ba],"FIXED":p[test,DEFAULT],
               "ADAPTIVE":adaptive[test],"STATIC_BEST":p[test,static],
               "RIDGE":ref[test,None]*np.exp(np.clip(ridge.predict(x[test]),-1000,1000)/10000),
               "LAST_PRICE":np.repeat(ref[test,None],5,axis=1)}
        f.update({"status":"RESEARCH_ONLY","learned_policy_enabled":bool(enabled),"static_action":static,
                  "validation_q_loss_bps":vloss,"validation_static_loss_bps":static_loss,
                  "states":len(table),"td_updates":updates,"action_counts":np.bincount(actions,minlength=len(ACTIONS)).tolist(),
                  "switches":int(sum(v[1]!=v[2] for v in chosen)),"models":{}})
        for name,pred in preds.items():
            error=abs(pred-actual[test]); normalized=10000*error/ref[test,None]
            hit=np.sign(pred-ref[test,None])==np.sign(actual[test]-ref[test,None])
            records[name].append((o[test],error,normalized,hit))
            f["models"][name]={"mae_bps":float(normalized.mean()),"mae":float(error.mean())}
    summary={}; comparisons={}
    for name,rows in records.items():
        if not rows: continue
        origins,error,normalized,hit=[np.concatenate([v[j] for v in rows]) for j in range(4)]
        summary[name]={"n":len(origins),"mae":float(error.mean()),"mae_bps":float(normalized.mean()),
            "horizons":[{"horizon":h+1,"mae":float(error[:,h].mean()),"mae_bps":float(normalized[:,h].mean()),
                         "direction_accuracy":float(hit[:,h].mean())} for h in range(5)]}
    if records["Q_LEARNING"]:
        origins=np.concatenate([v[0] for v in records["Q_LEARNING"]])
        base=np.concatenate([v[2] for v in records["Q_LEARNING"]]).mean(axis=1)
        for name in names[1:]:
            delta=base-np.concatenate([v[2] for v in records[name]]).mean(axis=1)
            comparisons[name]={"mean_loss_difference_bps":float(delta.mean()),"interval":interval(delta,origins,step)}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"folds":folds,"summary":summary,"comparisons":comparisons,
            "actions":[{"id":j,"q":q,"r":R} for j,q in enumerate(ACTIONS)],"gamma":GAMMA,"alpha":ALPHA,"switch_penalty_bps":PENALTY,
            "note":"Sequential log-price Kalman state, discrete approximate state, delayed one-step TD updates on matured five-candle losses, 12 training replay epochs. Frozen validation/test policy; reset on gaps/source changes. Validation fallback to constant window-refitted Kalman if Q policy fails 0.5% improvement. Matched V1, Ridge and naive baselines; repeated historical holdouts and unadjusted intervals are exploratory. No live promotion."}
