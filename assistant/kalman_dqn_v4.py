"""Small NumPy Double DQN for sequential Kalman noise control, research only."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_bandit import ACTIONS as Q_VALUES,DEFAULT as Q_DEFAULT,R,samples,choose
from assistant.kalman_dqn import Agent as V3Agent,replay as v3_replay
from itertools import product
from assistant.kalman_qlearning import Filter,replay as tabular_replay
from assistant.kalman_walkforward_v2 import interval

VERSION="kalman-dqn-v4"
# Compact action space: three Q values, two damping values, two blend weights.
ACTIONS=tuple(product((1,2,3),(.5,1.),(.35,1.)))+((2,0.,0.),)
DEFAULT=ACTIONS.index((2,1.,1.))
PENALTY=.5
GAMMA=.95
ALPHA=.001
EPOCHS=8
BATCH=64
CAPACITY=8192
SYNC=100
DIM=14

class Agent:
    def __init__(self,seed=42):
        self.rng=np.random.default_rng(seed)
        sizes=(DIM,32,32,len(ACTIONS))
        self.params=[]
        for a,b in zip(sizes,sizes[1:]):
            self.params.extend([self.rng.normal(0,np.sqrt(2/a),(a,b)),np.zeros(b)])
        # Small non-optimistic final weights, zero-centered relative rewards.
        self.params[-2]*=.1
        self.target=[p.copy() for p in self.params]
        self.m=[np.zeros_like(p) for p in self.params]
        self.v=[np.zeros_like(p) for p in self.params]
        self.buffer=[]; self.pos=0; self.steps=0; self.seen=0; self.last_loss=None
    @staticmethod
    def forward(x,p):
        h1=np.maximum(0,x@p[0]+p[1])
        h2=np.maximum(0,h1@p[2]+p[3])
        return h1,h2,h2@p[4]+p[5]
    def action(self,s,epsilon=0.):
        if epsilon and self.rng.random()<epsilon:
            return int(self.rng.integers(len(ACTIONS)))
        return int(np.argmax(self.forward(s[None,:],self.params)[2][0]))
    def add(self,s,a,r,next_state,terminal):
        item=(s.copy(),a,r,next_state.copy(),terminal)
        if len(self.buffer)<CAPACITY: self.buffer.append(item)
        else: self.buffer[self.pos]=item
        self.pos=(self.pos+1)%CAPACITY
        self.seen+=1
        if len(self.buffer)>=BATCH and self.seen%8==0: self.train()
    def train(self):
        batch=[self.buffer[i] for i in self.rng.choice(len(self.buffer),BATCH,replace=False)]
        x=np.array([v[0] for v in batch]); actions=np.array([v[1] for v in batch])
        reward=np.array([v[2] for v in batch]); nxt=np.array([v[3] for v in batch])
        done=np.array([v[4] for v in batch],dtype=bool)
        idx=np.arange(BATCH)
        best=self.forward(nxt,self.params)[2].argmax(axis=1)
        y=reward+GAMMA*(~done)*self.forward(nxt,self.target)[2][idx,best]
        h1,h2,q=self.forward(x,self.params)
        err=q[idx,actions]-y
        self.last_loss=float(np.mean(np.where(abs(err)<=1,.5*err**2,abs(err)-.5)))
        dq=np.zeros_like(q); dq[idx,actions]=np.clip(err,-1,1)/BATCH
        p=self.params
        dh2=(dq@p[4].T)*(h2>0)
        dh1=(dh2@p[2].T)*(h1>0)
        grads=[x.T@dh1,dh1.sum(0),h1.T@dh2,dh2.sum(0),h2.T@dq,dq.sum(0)]
        norm=np.sqrt(sum(np.sum(g*g) for g in grads))
        scale=min(1.,5/max(float(norm),1e-12))
        self.steps+=1
        for i,g in enumerate(grads):
            g=g*scale
            self.m[i]=.9*self.m[i]+.1*g
            self.v[i]=.999*self.v[i]+.001*g*g
            p[i]-=ALPHA*(self.m[i]/(1-.9**self.steps))/(np.sqrt(self.v[i]/(1-.999**self.steps))+1e-8)
        if self.steps%SYNC==0:self.target=[p.copy() for p in self.params]

def state(f,history,previous,matured):
    z=history[-1]
    returns=np.diff(history)
    # Fixed scaling, no fit on test or future values.
    return np.clip(np.array([
        np.std(returns)*10000/10, np.std(returns[-5:])*10000/10,
        (z-history[-6])*10000/30,(z-history[0])*10000/60,
        (z-f.level)*10000/20,f.slope*10000/10,
        f.innovation*10000/20,np.sqrt(max(f.a,0))*10000/20,
        np.sqrt(max(f.d,0))*10000/10,f.b/R,
        (ACTIONS[previous][0]-Q_DEFAULT)/2,matured/30,
        ACTIONS[previous][1],ACTIONS[previous][2]
    ]),-10,10)

def replay(bars,step,agent,lo,hi,learn=False,epsilon=0.):
    f=None; previous=DEFAULT; last=None; source=None; count=0
    history=[]; pending=[]; matured=0.; results={}
    for b in bars:
        origin=b["time"]+step
        if origin>hi:break
        if b.get("source") not in ("ea_utc","historical_csv") or not np.isfinite(b["close"]) or b["close"]<=0:
            f=None; pending=[]; last=None; continue
        z=float(np.log(b["close"]))
        if f is None or b["time"]-last!=step or source!=b["source"]:
            f=Filter(z); previous=DEFAULT; count=1; history=[z]; pending=[]; matured=0.
            last=b["time"]; source=b["source"]; continue
        last=b["time"];source=b["source"];count+=1
        history.append(z);history=history[-21:]
        for item in pending:item["actual"].append(b["close"])
        ready=[v for v in pending if len(v["actual"])==5]
        pending=[v for v in pending if len(v["actual"])<5]
        for item in ready:
            truth=np.array(item["actual"])
            loss=float(10000*np.mean(abs(item["pred"]-truth))/item["ref"])
            naive=float(10000*np.mean(abs(item["ref"]-truth))/item["ref"])
            matured=loss
            if learn and item["next"] is not None:
                # Relative to naive, scaled and clipped; switching cost still in bps.
                reward=float(np.clip((naive-loss-switch_cost(item["action"],item["previous"]))/20,-5,5))
                agent.add(item["state"],item["action"],reward,item["next"],item["terminal"])
        active=lo<=origin<hi and count>=40
        s=state(f,history,previous,matured) if count>=40 else None
        for item in pending:
            if item["next"] is None:
                item["next"]=s.copy()
                item["terminal"]=origin+5*step>hi
        action=agent.action(s,epsilon if learn else 0.) if active else DEFAULT
        f.update(z,ACTIONS[action][0])
        if active and origin+5*step<=hi:
            pred=projection(f,b["close"],action)
            if np.isfinite(pred).all() and np.all(pred>0):
                results[origin]=(pred,action,previous)
                pending.append({"state":s,"action":action,"previous":previous,"ref":b["close"],
                                "pred":pred,"actual":[],"next":None,"terminal":False})
        previous=action
    return results

def projection(f,ref,action):
    _,damping,weight=ACTIONS[action]
    increments=np.cumsum(damping**np.arange(1,6))
    kalman=np.exp(f.level)*(1+increments*f.slope)
    return ref+weight*(kalman-ref)

def switch_cost(a,b):
    qa,da,wa=ACTIONS[a];qb,db,wb=ACTIONS[b]
    return PENALTY*(abs(qa-qb)+abs(da-db)+abs(wa-wb))

def static_replay(bars,step,lo,hi,action):
    class Constant:
        def action(self,s,epsilon=0.): return action
    return replay(bars,step,Constant(),lo,hi)

def evaluate(bars,step=900):
    data=list(samples(bars,step)); n=len(data)
    if n<1000: return {"status":"INSUFFICIENT_DATA","samples":n}
    o,t,x,ref,p,adaptive,actual=[np.asarray([v[j] for v in data]) for j in range(7)]
    loss=10000*np.mean(abs(p-actual[:,None,:])/ref[:,None,None],axis=2)
    names=("V4_GATED","V4_RAW","V3_RAW","V3_GATED","V4_STATIC","BANDIT_V1","FIXED","ADAPTIVE","STATIC_BEST","RIDGE","LAST_PRICE")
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
        agent=Agent(42+i)
        for epoch in range(EPOCHS):
            replay(bars,step,agent,int(o[0]),cut,True,max(.1,.45-.05*epoch))
        val_idx=np.flatnonzero(val); idx=np.flatnonzero(test)
        static=int(np.argmin(loss[val].mean(axis=0)))
        static_loss=float(loss[val,static].mean())
        val_pred=replay(bars,step,agent,cut,boundary)
        test_pred=replay(bars,step,agent,boundary,stop)
        if any(int(o[j]) not in val_pred for j in val_idx) or any(int(o[j]) not in test_pred for j in idx):
            f["status"]="INCOMPLETE_REPLAY";continue
        def prices(replayed,indices):
            return np.array([replayed[int(o[j])][0] for j in indices])
        def val_error(replayed):
            return float((10000*abs(prices(replayed,val_idx)-actual[val])/ref[val,None]).mean())
        vloss=val_error(val_pred)
        # Compare with the best constant action from the same expanded action space.
        ranked=[]
        for action in range(len(ACTIONS)):
            v=static_replay(bars,step,cut,boundary,action)
            if all(int(o[j]) in v for j in val_idx): ranked.append((val_error(v),action))
        if not ranked:
            f["status"]="INCOMPLETE_STATIC_REPLAY";continue
        static_v4_loss,static_v4=min(ranked)
        constant=static_replay(bars,step,boundary,stop,static_v4)
        if any(int(o[j]) not in constant for j in idx):
            f["status"]="INCOMPLETE_STATIC_TEST";continue
        constant_prices=prices(constant,idx)
        # Require improvement over expanded static AND naive validation baseline.
        naive_loss=float((10000*abs(ref[val,None]-actual[val])/ref[val,None]).mean())
        enabled=vloss<.995*min(static_v4_loss,static_loss,naive_loss)
        raw=[test_pred[int(o[j])] for j in idx]
        raw_prices=prices(test_pred,idx)
        chosen=raw if enabled else [constant[int(o[j])] for j in idx]
        seq=np.array([v[0] for v in chosen]);actions=np.array([v[1] for v in chosen])
        v3=V3Agent(42+i)
        for epoch in range(EPOCHS):
            v3_replay(bars,step,v3,int(o[0]),cut,True,max(.1,.45-.05*epoch))
        v3v=v3_replay(bars,step,v3,cut,boundary)
        v3t=v3_replay(bars,step,v3,boundary,stop)
        if any(int(o[j]) not in v3v for j in val_idx) or any(int(o[j]) not in v3t for j in idx):
            f["status"]="INCOMPLETE_V3_REPLAY";continue
        v3_loss=val_error(v3v)
        v3_raw=prices(v3t,idx)
        v3_enabled=v3_loss<.995*static_loss
        bandits=[HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=8,min_samples_leaf=40,
                 l2_regularization=10,random_state=42).fit(x[fit],loss[fit,j]) for j in range(len(Q_VALUES))]
        va=choose(bandits,x[val])
        ba=choose(bandits,x[test]) if loss[val][np.arange(val.sum()),va].mean()<.995*static_loss else np.full(test.sum(),static,dtype=int)
        target=10000*np.log(actual/ref[:,None])
        ridge=make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x[fit],target[fit])
        preds={"V4_GATED":seq,"V4_RAW":raw_prices,"V3_RAW":v3_raw,"V3_GATED":v3_raw if v3_enabled else p[test,static],"V4_STATIC":constant_prices,"BANDIT_V1":p[test][np.arange(test.sum()),ba],"FIXED":p[test,Q_DEFAULT],
               "ADAPTIVE":adaptive[test],"STATIC_BEST":p[test,static],
               "RIDGE":ref[test,None]*np.exp(np.clip(ridge.predict(x[test]),-1000,1000)/10000),
               "LAST_PRICE":np.repeat(ref[test,None],5,axis=1)}
        f.update({"status":"RESEARCH_ONLY","learned_policy_enabled":bool(enabled),"static_action":static_v4,"validation_v4_static_loss_bps":static_v4_loss,"validation_naive_loss_bps":naive_loss,
                  "validation_q_loss_bps":vloss,"validation_static_loss_bps":static_loss,
                  "states":14,"td_updates":agent.seen,"gradient_updates":agent.steps,"replay_size":len(agent.buffer),"last_huber_loss":agent.last_loss,"v3_enabled":bool(v3_enabled),"validation_v3_loss_bps":v3_loss,"raw_action_counts":np.bincount([v[1] for v in raw],minlength=len(ACTIONS)).tolist(),"raw_switches":int(sum(v[1]!=v[2] for v in raw)),"action_counts":np.bincount(actions,minlength=len(ACTIONS)).tolist(),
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
    if records["V4_GATED"]:
        origins=np.concatenate([v[0] for v in records["V4_GATED"]])
        base=np.concatenate([v[2] for v in records["V4_GATED"]]).mean(axis=1)
        for name in names[1:]:
            delta=base-np.concatenate([v[2] for v in records[name]]).mean(axis=1)
            comparisons[name]={"mean_loss_difference_bps":float(delta.mean()),"interval":interval(delta,origins,step)}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"folds":folds,"summary":summary,"comparisons":comparisons,
            "actions":[{"id":j,"q":Q_VALUES[q],"r":R,"damping":d,"blend":w} for j,(q,d,w) in enumerate(ACTIONS)],"gamma":GAMMA,"alpha":ALPHA,"epochs":EPOCHS,"batch_size":BATCH,"buffer_capacity":CAPACITY,"target_sync_updates":SYNC,"switch_penalty_bps":PENALTY,
            "note":"V4 controls Q, slope damping and blend toward last price, including an exact last-price action. Switching penalty is weighted by parameter changes. Gated policy must beat expanded static, original static and naive validation loss; fallback uses expanded static. V3 retrained on matching folds. Raw policies are diagnostic only. One seed per fold, reused historical periods, no live promotion."}
