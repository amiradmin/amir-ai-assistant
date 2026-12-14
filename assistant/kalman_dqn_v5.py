"""Small NumPy Double DQN for sequential Kalman noise control, research only."""
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman_bandit import ACTIONS as Q_VALUES,DEFAULT as Q_DEFAULT,R,samples,choose
from assistant.kalman_directional import score
from assistant.kalman_walkforward_v2 import nonoverlap
from assistant.kalman_dqn_v4 import ACTIONS,DEFAULT,projection,switch_cost,state
from sklearn.linear_model import LogisticRegression
from itertools import product
from assistant.kalman_qlearning import Filter,replay as tabular_replay
from assistant.kalman_walkforward_v2 import interval

VERSION="kalman-dqn-v5"
PENALTY=.5
COST=2.
SEEDS=(42,73,109)
MIN_SIGNALS=30
GAMMA=.95
ALPHA=.001
EPOCHS=5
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

def replay(bars,step,agent,lo,hi,learn=False,epsilon=0.,cost=COST):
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
                move=10000*(item["pred"][-1]/item["ref"]-1)
                direction=int(np.sign(move)) if abs(move)>cost+1 else 0
                actual_move=10000*(truth[-1]/item["ref"]-1)
                net=direction*actual_move-cost*(direction!=0)
                reward=float(np.clip((.5*(naive-loss)+.5*net-switch_cost(item["action"],item["previous"]))/20,-5,5))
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

def decisions(pred,ref,threshold):
    move=10000*(pred[:,-1]/ref-1)
    return np.where(abs(move)>threshold,np.sign(move),0).astype(int)

def threshold_policy(pred,ref,origins,returns,cost):
    best=0.; threshold=None
    for extra in (1.,3.,5.,10.,20.):
        q=cost+extra
        a=nonoverlap(origins,decisions(pred,ref,q),5,900)
        s=score(a,returns,cost)
        if s["signals"]>=MIN_SIGNALS and s["mean_net_bps_per_origin"]>best:
            best=s["mean_net_bps_per_origin"];threshold=q
    return threshold,best

def evaluate(bars,step=900,cost=COST):
    data=list(samples(bars,step)); n=len(data)
    if n<1000:return {"status":"INSUFFICIENT_DATA","samples":n}
    o,t,x,ref,p,adaptive,actual=[np.asarray([v[j] for v in data]) for j in range(7)]
    ret=10000*(actual[:,-1]/ref-1)
    names=("V5_GATED","V5_RAW","V5_SEED_42","V5_SEED_73","V5_SEED_109","FIXED","ADAPTIVE","RIDGE","MOMENTUM","LOGISTIC","WAIT")
    records={k:[] for k in names}; folds=[]
    for i in range(5):
        start=int(n*(5+i)/10);end=int(n*(6+i)/10)
        boundary=int(o[start]);stop=int(o[end]) if end<n else int(t[-1])+1
        cut=int(o[int(start*.8)])
        fit=(o<cut)&(t<=cut);val=(o>=cut)&(o<boundary)&(t<=boundary)
        test=(o>=boundary)&(o<stop)&(t<=stop)
        f={"fold":i+1,"fit_n":int(fit.sum()),"validation_n":int(val.sum()),"test_n":int(test.sum())}
        folds.append(f)
        if min(fit.sum(),val.sum(),test.sum())<100 or len(np.unique(ret[fit]>0))<2:
            f["status"]="INSUFFICIENT_SPLITS";continue
        vi=np.flatnonzero(val);ti=np.flatnonzero(test)
        vp=[];tp=[];seed_info=[]
        for seed in SEEDS:
            agent=Agent(seed)
            for epoch in range(EPOCHS):
                replay(bars,step,agent,int(o[0]),cut,True,max(.1,.45-.07*epoch),cost)
            v=replay(bars,step,agent,cut,boundary,cost=cost)
            z=replay(bars,step,agent,boundary,stop,cost=cost)
            if any(int(o[j]) not in v for j in vi) or any(int(o[j]) not in z for j in ti):break
            vp.append(np.array([v[int(o[j])][0] for j in vi]))
            tp.append(np.array([z[int(o[j])][0] for j in ti]))
            seed_info.append({"seed":seed,"updates":agent.steps,"replay_size":len(agent.buffer),
                "action_counts":np.bincount([z[int(o[j])][1] for j in ti],minlength=len(ACTIONS)).tolist()})
        if len(vp)!=len(SEEDS):
            f["status"]="INCOMPLETE_REPLAY";continue
        ridge=make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x[fit],10000*np.log(actual[fit]/ref[fit,None]))
        def ridge_price(mask):
            return ref[mask,None]*np.exp(np.clip(ridge.predict(x[mask]),-1000,1000)/10000)
        # 5-bar past momentum is x column 4 (first return in extract_features).
        def momentum(mask):
            return ref[mask,None]*np.exp(np.clip(x[mask,4,None]*np.arange(1,6)/5,-1000,1000)/10000)
        vpred={"V5_RAW":np.mean(vp,axis=0),"FIXED":p[val,Q_DEFAULT],"ADAPTIVE":adaptive[val],
               "RIDGE":ridge_price(val),"MOMENTUM":momentum(val)}
        tpred={"V5_RAW":np.mean(tp,axis=0),"FIXED":p[test,Q_DEFAULT],"ADAPTIVE":adaptive[test],
               "RIDGE":ridge_price(test),"MOMENTUM":momentum(test)}
        for j,seed in enumerate(SEEDS):
            vpred[f"V5_SEED_{seed}"]=vp[j];tpred[f"V5_SEED_{seed}"]=tp[j]
        policies={};thresholds={};validation={}
        for name,pred in vpred.items():
            q,net=threshold_policy(pred,ref[val],o[val],ret[val],cost)
            thresholds[name]=q;validation[name]=net
            policies[name]=decisions(tpred[name],ref[test],q) if q is not None else np.zeros(test.sum(),dtype=int)
        # A simple probability-based directional comparator, without RL.
        clf=make_pipeline(StandardScaler(),LogisticRegression(C=.1,max_iter=500)).fit(x[fit],ret[fit]>0)
        pv=clf.predict_proba(x[val])[:,1];pt=clf.predict_proba(x[test])[:,1]
        qbest=None;netbest=0.
        def prob_actions(p,q):return np.where(p>=q,1,np.where(p<=1-q,-1,0))
        for q in (.55,.60,.65,.70,.75,.80):
            v=score(nonoverlap(o[val],prob_actions(pv,q),5,step),ret[val],cost)
            if v["signals"]>=MIN_SIGNALS and v["mean_net_bps_per_origin"]>netbest:
                netbest=v["mean_net_bps_per_origin"];qbest=q
        policies["LOGISTIC"]=prob_actions(pt,qbest) if qbest is not None else np.zeros(test.sum(),dtype=int)
        thresholds["LOGISTIC"]=qbest;validation["LOGISTIC"]=netbest
        # Require positive validation net and exceed every simple comparator.
        # At least two individual seeds must also have positive validation net.
        benchmark=max(validation[k] for k in ("FIXED","ADAPTIVE","RIDGE","MOMENTUM","LOGISTIC"))
        enabled=validation["V5_RAW"]>max(0.,benchmark) and sum(validation[f"V5_SEED_{s}"]>0 for s in SEEDS)>=2
        policies["V5_GATED"]=policies["V5_RAW"].copy() if enabled else np.zeros(test.sum(),dtype=int)
        tpred["V5_GATED"]=tpred["V5_RAW"] # Forecast remains diagnostic even when decisions abstain.
        policies["WAIT"]=np.zeros(test.sum(),dtype=int)
        tpred["WAIT"]=np.repeat(ref[test,None],5,axis=1)
        f.update({"status":"RESEARCH_ONLY","enabled":bool(enabled),"validation_net_per_origin":validation,
                  "thresholds":thresholds,"seeds":seed_info,"models":{}})
        for name in names:
            actions=policies[name]
            pred=tpred.get(name)
            err=None if pred is None else 10000*abs(pred-actual[test])/ref[test,None]
            records[name].append((o[test],actions,ret[test],err))
            f["models"][name]={"policy":score(nonoverlap(o[test],actions,5,step),ret[test],cost),
                "mae_bps":None if err is None else float(err.mean())}
    summary={}; comparisons={}
    for name,rows in records.items():
        if not rows:continue
        origins,actions,returns=[np.concatenate([v[j] for v in rows]) for j in range(3)]
        actions=nonoverlap(origins,actions,5,step)
        net=actions*returns-cost*(actions!=0)
        errors=None if rows[0][3] is None else np.concatenate([v[3] for v in rows])
        policy=score(actions,returns,cost)
        offset=0;fold_net=[]
        for row in rows:
            length=len(row[0]);fold_net.append(float(net[offset:offset+length].mean()));offset+=length
        ci=interval(net,origins,step);long=ci["5"]["interval"]
        gate=len(rows)==5 and policy["signals"]>=100 and sum(v>0 for v in fold_net)>=4 and not any(v<0 for v in fold_net) and long is not None and long[0]>0
        summary[name]={"policy":policy,"mae_bps":None if errors is None else float(errors.mean()),
            "positive_folds":sum(v>0 for v in fold_net),"negative_folds":sum(v<0 for v in fold_net),
            "net_interval":ci,"research_gate":"PASS_DESCRIPTIVE" if gate else "REJECT",
            "cost_sensitivity":[{"cost_bps":c,**score(actions,returns,c)} for c in sorted(set([0.,1.,2.,5.,10.,cost]))]}
        comparisons[name]=(origins,net)
    paired={}
    if "V5_GATED" in comparisons:
        origins,net=comparisons["V5_GATED"]
        for name,(other_o,other_net) in comparisons.items():
            if name=="V5_GATED":continue
            if np.array_equal(origins,other_o):
                delta=net-other_net
                paired[name]={"net_difference_per_origin":float(delta.mean()),"interval":interval(delta,origins,step)}
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"cost_bps":cost,"seeds":list(SEEDS),
        "epochs":EPOCHS,"folds":folds,"summary":summary,"comparisons":paired,
        "note":"Three-seed mean forecast; reward equally weights improvement over naive price error and hypothetical cost-adjusted directional movement, less switching penalty. Raw means validation-thresholded without the cross-model gate; it is not an unfiltered trade policy. Forecast MAE is separate from nonoverlapping action performance. V5_GATED abstains unless validation exceeds simple benchmarks and two seeds are positive. Logistic has no price forecast. Costs are assumed, returns close-to-close, not fills. Reused historical periods and intervals exploratory; no live promotion."}
