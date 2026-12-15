"""Frozen RL inference for forward research, using a fixed causal replay window."""
import numpy as np
from assistant.kalman_rl_artifacts import FrozenAgent,FORMAT,digest,STEP
from assistant import kalman_dqn_v4 as v4
from assistant.kalman_qlearning import Filter
from assistant.kalman import estimate_trend
from assistant.kalman_bandit import project

MODELS=("DQN_V4","DQN_V5","ORIGINAL","ADAPTIVE","LAST_PRICE")
WINDOW=180

def load_agents(key,payload):
    if digest(payload)!=key or payload.get("format")!=FORMAT or payload.get("timeframe")!="M15":
        raise ValueError("Artifact integrity or format mismatch")
    if payload.get("actions")!=[list(a) for a in v4.ACTIONS] or payload.get("q_values")!=list(v4.Q_VALUES):
        raise ValueError("Artifact action space mismatch")
    expected={("kalman-dqn-v4",42),("kalman-dqn-v5",42),("kalman-dqn-v5",73),("kalman-dqn-v5",109)}
    records=payload["agents"]
    if len(records)!=4 or {(a["algorithm"],a["seed"]) for a in records}!=expected:
        raise ValueError("Incomplete artifact cohort")
    return [(a["algorithm"],a["seed"],FrozenAgent(a)) for a in records]

def recent_tail(bars,now):
    tail=[]
    for b in bars:
        if b["time"]+STEP>now:continue
        if b.get("source")!="ea_utc" or not np.isfinite(b["close"]) or b["close"]<=0:
            tail=[];continue
        if tail and b["time"]-tail[-1]["time"]!=STEP:tail=[]
        tail.append(b)
    return tail[-WINDOW:]

def forecast_agent(history,agent):
    """Reconstruct sequential filter state from a bounded past window each origin.

    No future bars or updates to weights. Historical simulated intermediate
    forecasts are used only to reconstruct the matured-error state feature.
    This is deliberately not a persistent streaming filter.
    """
    f=Filter(float(np.log(history[0]["close"])))
    previous=v4.DEFAULT
    zhistory=[float(np.log(history[0]["close"]))]
    pending=[];matured=0.;pred=None;action=previous
    for i,b in enumerate(history[1:],2):
        ref=float(b["close"]);z=float(np.log(ref))
        zhistory.append(z);zhistory=zhistory[-21:]
        for item in pending:item[2].append(ref)
        for prices,base,truth in pending:
            if len(truth)==5:matured=float(10000*np.mean(abs(prices-np.array(truth))/base))
        pending=[v for v in pending if len(v[2])<5]
        action=agent.action(v4.state(f,zhistory,previous,matured)) if i>=40 else v4.DEFAULT
        f.update(z,v4.ACTIONS[action][0])
        if i>=40:
            pred=v4.projection(f,ref,action)
            if not np.isfinite(pred).all() or np.any(pred<=0):raise ValueError("Invalid RL projection")
            pending.append((pred,ref,[]))
        previous=action
    if pred is None:raise ValueError("Insufficient replay history")
    return pred,int(action)

def forecasts(history,agents):
    if len(history)<40:raise ValueError("Insufficient contiguous history")
    history=history[-WINDOW:]
    ref=float(history[-1]["close"])
    if any(b.get("source")!="ea_utc" or not np.isfinite(b["close"]) or b["close"]<=0 for b in history) or any(b["time"]-a["time"]!=STEP for a,b in zip(history,history[1:])):
        raise ValueError("Invalid live history")
    fixed=project(estimate_trend(history,STEP)[-1])
    adaptive=project(estimate_trend(history,STEP,adaptive_noise=True)[-1])
    groups={"kalman-dqn-v4":[],"kalman-dqn-v5":[]};actions={}
    for algorithm,seed,agent in agents:
        pred,action=forecast_agent(history,agent)
        groups[algorithm].append(pred);actions[algorithm+":"+str(seed)]=action
    result={"DQN_V4":np.mean(groups["kalman-dqn-v4"],axis=0),
            "DQN_V5":np.mean(groups["kalman-dqn-v5"],axis=0),
            "ORIGINAL":fixed,"ADAPTIVE":adaptive,"LAST_PRICE":np.repeat(ref,5)}
    if any(p.shape!=(5,) or not np.isfinite(p).all() or np.any(p<=0) for p in result.values()):
        raise ValueError("Invalid forecast cohort")
    return {k:p.tolist() for k,p in result.items()},actions
