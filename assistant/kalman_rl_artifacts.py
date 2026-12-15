"""Versioned, JSON-only frozen RL inference artifacts. No pickle or live promotion."""
import hashlib
import json
import numpy as np
from assistant import kalman_dqn_v4 as v4, kalman_dqn_v5 as v5
from assistant.kalman_bandit import samples

FORMAT="kalman-rl-frozen-v1"
STEP=900
SHAPES=((14,32),(32,),(32,32),(32,),(32,13),(13,))

def digest(payload):
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def freeze(agent,module,seed):
    weights=[np.asarray(p,dtype=float) for p in agent.params]
    if tuple(p.shape for p in weights)!=SHAPES or not all(np.isfinite(p).all() for p in weights):
        raise ValueError("Invalid trained weights")
    return {"algorithm":module.VERSION,"seed":seed,"weights":[p.tolist() for p in weights],
            "gradient_updates":agent.steps,"matured_transitions":agent.seen}

class FrozenAgent:
    def __init__(self,record):
        if record["algorithm"] not in (v4.VERSION,v5.VERSION):
            raise ValueError("Unsupported algorithm")
        self.params=[np.asarray(p,dtype=float) for p in record["weights"]]
        if tuple(p.shape for p in self.params)!=SHAPES or not all(np.isfinite(p).all() for p in self.params):
            raise ValueError("Invalid artifact weights")
    def action(self,state,epsilon=0.):
        if epsilon: raise ValueError("Frozen inference cannot explore")
        state=np.asarray(state,dtype=float)
        if state.shape!=(14,) or not np.isfinite(state).all():raise ValueError("Invalid state")
        return int(np.argmax(v4.Agent.forward(state[None,:],self.params)[2][0]))

def train(bars):
    """Fit on early chronological data; keep final 20% for diagnostic replay."""
    data=list(samples(bars,STEP))
    if len(data)<1000:return None
    origins=np.array([v[0] for v in data]);targets=np.array([v[1] for v in data])
    cut=int(origins[int(len(data)*.8)])
    fit=(origins<cut)&(targets<=cut);test=origins>=cut
    if min(fit.sum(),test.sum())<100:return None
    end=int(targets[-1])+1
    idx=np.flatnonzero(test)
    truth=np.array([data[j][6] for j in idx])
    ref=np.array([data[j][3] for j in idx])
    def mae(pred):return float(np.mean(10000*abs(pred-truth)/ref[:,None]))
    agents=[];predictions={}
    for module,seeds in ((v4,(42,)),(v5,v5.SEEDS)):
        preds=[]
        for seed in seeds:
            agent=module.Agent(seed)
            for epoch in range(module.EPOCHS):
                module.replay(bars,STEP,agent,int(origins[0]),cut,True,max(.1,.45-.05*epoch))
            record=freeze(agent,module,seed)
            frozen=FrozenAgent(record)
            original=module.replay(bars,STEP,agent,cut,end)
            restored=module.replay(bars,STEP,frozen,cut,end)
            for j in idx:
                o=int(origins[j])
                if o not in original or o not in restored or original[o][1]!=restored[o][1] or not np.array_equal(original[o][0],restored[o][0]):
                    raise ValueError("Artifact replay parity failed")
            preds.append(np.array([restored[int(origins[j])][0] for j in idx]))
            agents.append(record)
        predictions[module.VERSION]=mae(np.mean(preds,axis=0))
    return {"format":FORMAT,"timeframe":"M15","step":STEP,"fit_end":cut,"data_end":int(targets[-1]),
            "fit_n":int(fit.sum()),"diagnostic_n":int(test.sum()),"samples":len(data),
            "actions":[list(a) for a in v4.ACTIONS],"q_values":list(v4.Q_VALUES),
            "agents":agents,"diagnostic_mae_bps":dict(predictions,last_price=mae(ref[:,None])),
            "replay_parity":True,"status":"RESEARCH_ONLY",
            "note":"Frozen weights only, not optimizer or replay state. Final chronological slice is diagnostic, not independent of earlier project research. No live forecasts or trading actions."}
