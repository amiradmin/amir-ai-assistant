"""Matched-window V1 vs OHLCV feature experiments, selected on validation only."""
import numpy as np
from assistant.kalman_directional import features,evaluate_samples
from assistant.kalman_learning import eligible_windows
from assistant.kalman_market_features import groups_with_reason,GROUPS

def evaluate(bars,step,cost_bps=2.0):
    data=[]
    eligible=0
    exclusions={}
    short=step==900
    for history,future in eligible_windows(bars,step,adaptive=short,short_m15=short):
        x=features(history,step)
        if x is None:
            continue
        eligible+=1
        g,reason=groups_with_reason(history,step)
        if g is None:
            exclusions[reason]=exclusions.get(reason,0)+1
            continue
        ref=history[-1]["close"]
        data.append((history[-1]["time"]+step,future[-1]["time"]+step,x,g,
                     10000*(np.array([b["close"] for b in future])/ref-1)))
    if len(data)<1000:
        return {"status":"INSUFFICIENT_DATA","samples":len(data),"v1_eligible":eligible,"excluded":eligible-len(data),"exclusion_reasons":exclusions,"minimum":1000}
    experiments={}
    configurations={"V1":(),"ALL":GROUPS,**{g:(g,) for g in GROUPS}}
    for name,keys in configurations.items():
        rows=[(o,t,np.concatenate([x]+[g[k] for k in keys]),y) for o,t,x,g,y in data]
        experiments[name]=evaluate_samples(rows,cost_bps)
    chosen=[]
    for h in range(5):
        candidates=[]
        for name,result in experiments.items():
            stats=result.get("stats",[])
            if len(stats)>h and "validation_brier" in stats[h]:
                candidates.append((stats[h]["validation_brier"],name,stats[h]))
        if not candidates:
            continue
        _,name,row=min(candidates,key=lambda v:v[0])
        base=experiments["V1"]["stats"][h]
        chosen.append({"horizon":h+1,"selected":name,"result":row,
                       "v1_brier":base.get("brier"),"v1_policy":base.get("policy")})
    return {"status":"RESEARCH_ONLY","version":"market-features-v1","samples":len(data),
            "v1_eligible":eligible,"excluded":eligible-len(data),"exclusion_reasons":exclusions,"minimum_history":51,
            "feature_groups":list(GROUPS),"cost_bps":cost_bps,
            "experiments":experiments,"selected":chosen,
            "note":"Identical origins and splits across variants. Selection uses validation Brier only. Single-group additions are not causal feature importance. OHLCV uses tick volume, UTC clock features, rolling RSI and directional index approximations. No live promotion."}
