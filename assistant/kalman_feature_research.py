"""Matched-window V1 vs OHLCV feature experiments, selected on validation only."""
import numpy as np
from assistant.kalman_directional import features,evaluate_samples
from assistant.kalman_learning import eligible_windows
from assistant.kalman_market_features import groups_with_reason,GROUPS

def evaluate(bars,step,cost_bps=2.0):
    data=[]
    eligible=0
    exclusions={}
    short_exclusions={}
    short_data=[]
    short=step==900
    for history,future in eligible_windows(bars,step,adaptive=short,short_m15=short):
        x=features(history,step)
        if x is None:
            continue
        eligible+=1
        short_g,short_reason=groups_with_reason(history,step,short=True)
        if short_g is None:
            short_exclusions[short_reason]=short_exclusions.get(short_reason,0)+1
        else:
            short_data.append((history[-1]['time']+step,future[-1]['time']+step,x,short_g,10000*(np.array([b['close'] for b in future])/history[-1]['close']-1)))
        g,reason=groups_with_reason(history,step)
        if g is None:
            exclusions[reason]=exclusions.get(reason,0)+1
            continue
        ref=history[-1]["close"]
        data.append((history[-1]["time"]+step,future[-1]["time"]+step,x,g,
                     10000*(np.array([b["close"] for b in future])/ref-1)))
    original_by_origin={r[0]:r for r in data}
    paired=[r for r in short_data if r[0] in original_by_origin]
    def run(rows,mode):
        return evaluate_samples([(o,t,np.concatenate([x]+([g[k] for k in GROUPS] if mode else [])),y) for o,t,x,g,y in rows],cost_bps)
    adaptive={"original_eligible":len(data),"short_eligible":len(short_data),
              "matched_eligible":len(paired),"short_exclusion_reasons":short_exclusions,
              "short_minimum":24,"original_minimum":51}
    if len(paired)>=1000:
        adaptive["matched"]={"V1":run(paired,False),"SHORT":run(paired,True),
            "ORIGINAL":run([original_by_origin[r[0]] for r in paired],True)}
    if len(short_data)>=1000:
        adaptive["expanded"]={"V1":run(short_data,False),"SHORT":run(short_data,True)}
    adaptive["note"]="Matched compares original and short profiles on the same origins; expanded compares short profile with V1 on its own origins. Do not compare unmatched holdouts."
    if len(data)<1000:
        return {"status":"INSUFFICIENT_DATA","samples":len(data),"v1_eligible":eligible,"excluded":eligible-len(data),"exclusion_reasons":exclusions,"minimum":1000,"adaptive_history":adaptive}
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
            "adaptive_history":adaptive,"feature_groups":list(GROUPS),"cost_bps":cost_bps,
            "experiments":experiments,"selected":chosen,
            "note":"Identical origins and splits across variants. Selection uses validation Brier only. Single-group additions are not causal feature importance. OHLCV uses tick volume, UTC clock features, rolling RSI and directional index approximations. No live promotion."}
