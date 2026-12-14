"""Causal multi-timeframe context, matched origins, no forward filling stale bars."""
from bisect import bisect_right
from collections import Counter
import numpy as np
from assistant.kalman_directional import features,evaluate_samples
from assistant.kalman_learning import eligible_windows
from assistant.kalman_regime import classify,REGIMES,regime_profile

STEPS={"M1":60,"M5":300,"M15":900,"H1":3600,"H4":14400}
CONTEXT=("M1","M5","H1","H4")

def context_index(bars,step,profile=None):
    minimum=(profile or regime_profile(step))[0]
    times=[]; vectors=[]; reasons=[]
    segment=[]
    for b in bars:
        valid=b.get("source") in ("ea_utc","historical_csv") and np.isfinite(b["close"]) and b["close"]>0
        if not valid or (segment and (b["time"]-segment[-1]["time"]!=step or b["source"]!=segment[-1]["source"])):
            segment=[]
        if valid:
            segment.append(b)
        times.append(b["time"]+step)
        vector=None
        reason="INVALID_SOURCE_OR_PRICE" if not valid else "INSUFFICIENT_CONTIGUOUS_HISTORY"
        if len(segment)>=minimum:
            state=classify(segment[-minimum:],step,profile=profile)
            if state["regime"] in REGIMES:
                prices=np.array([v["close"] for v in segment[-minimum:]])
                ret=np.diff(np.log(prices))
                vector=np.r_[10000*ret[-3:].sum(),10000*ret[-10:].sum(),
                    10000*np.std(ret[-10:]),state["efficiency"],np.log1p(state["volatility_ratio"]),
                    [float(state["regime"]==r) for r in REGIMES]]
                reason=None
            else:
                reason=state["regime"]
        vectors.append(vector); reasons.append(reason)
    return times,vectors,reasons

def lookup(index,origin,step):
    times,vectors,reasons=index
    i=bisect_right(times,origin)-1
    if i<0:
        return None,"NO_CLOSED_CONTEXT"
    if origin-times[i]>=step:
        return None,"STALE_CONTEXT"
    return vectors[i],reasons[i]

def evaluate(primary,contexts,cost_bps=2.0):
    indexes={f:context_index(contexts.get(f,[]),STEPS[f]) for f in CONTEXT}
    profiles={"H1_SHORT":(16,4,10),"H4_SHORT":(12,3,8)}
    for f,profile in profiles.items():
        frame=f.split("_")[0]
        indexes[f]=context_index(contexts.get(frame,[]),STEPS[frame],profile)
    context_keys=tuple(indexes)
    data=[]; exclusions={f:Counter() for f in context_keys}; available=Counter()
    for history,future in eligible_windows(primary,900,adaptive=True,short_m15=True):
        x=features(history,900)
        if x is None:
            continue
        origin=history[-1]["time"]+900
        ref=history[-1]["close"]
        y=10000*(np.array([b["close"] for b in future])/ref-1)
        context={}
        for f in context_keys:
            vector,reason=lookup(indexes[f],origin,STEPS[f.split('_')[0]])
            if vector is None:
                exclusions[f][reason]+=1
            else:
                available[f]+=1
                context[f]=vector
        data.append((origin,future[-1]["time"]+900,x,context,y))
    # Each context experiment gets a matched V1 comparator. Full-context
    # intersection is optional and cannot silently remove single-frame research.
    configurations={f:(f,) for f in CONTEXT}
    configurations["M5_H1"]=("M5","H1")
    configurations["ALL"]=CONTEXT
    configurations.update({"H1_SHORT":("H1_SHORT",),"H4_SHORT":("H4_SHORT",),"M5_H1_SHORT":("M5","H1_SHORT"),"ALL_SHORT":("M1","M5","H1_SHORT","H4_SHORT")})
    experiments={}
    for name,keys in configurations.items():
        subset=[r for r in data if all(f in r[3] for f in keys)]
        baseline=[(o,t,x,y) for o,t,x,g,y in subset]
        enhanced=[(o,t,np.concatenate([x]+[g[f] for f in keys]),y) for o,t,x,g,y in subset]
        if len(subset)<1000:
            experiments[name]={"status":"INSUFFICIENT_DATA","samples":len(subset)}
            continue
        base=evaluate_samples(baseline,cost_bps)
        multi=evaluate_samples(enhanced,cost_bps)
        comparison=[]
        for a,b in zip(base.get("stats",[]),multi.get("stats",[])):
            if "validation_brier" not in a or "validation_brier" not in b:
                continue
            chosen="MULTI" if b["validation_brier"]<a["validation_brier"] else "V1"
            comparison.append({"horizon":a["horizon"],"selected":chosen,
                "v1_brier":a["brier"],"multi_brier":b["brier"],"baseline_brier":a["baseline_brier"],
                "v1_validation_brier":a["validation_brier"],"multi_validation_brier":b["validation_brier"],
                "v1_policy":a["policy"],"multi_policy":b["policy"],
                "selected_policy":b["policy"] if chosen=="MULTI" else a["policy"]})
        experiments[name]={"status":multi["status"],"samples":len(subset),"test_n":multi.get("test_n"),
                           "holdout_start":multi.get("holdout_start"),"comparison":comparison}
    # Direct profile comparison on identical origins, independent of expanded eligibility.
    matched_profiles={}
    for frame in ("H1","H4"):
        short=frame+"_SHORT"
        subset=[r for r in data if frame in r[3] and short in r[3]]
        entry={"samples":len(subset),"status":"INSUFFICIENT_DATA"}
        if len(subset)>=1000:
            entry={"samples":len(subset),"status":"RESEARCH_ONLY"}
            for name,key in (("ORIGINAL",frame),("SHORT",short)):
                entry[name]=evaluate_samples([(o,t,np.r_[x,g[key]],y) for o,t,x,g,y in subset],cost_bps)
        matched_profiles[frame]=entry
    return {"status":"RESEARCH_ONLY","version":"multi-timeframe-v2","short_profiles":{f:list(v) for f,v in profiles.items()},"matched_profiles":matched_profiles,"samples":len(data),
            "available":dict(available),"exclusions":{f:dict(v) for f,v in exclusions.items()},
            "context_bars":{f:len(contexts.get(f.split("_")[0],[])) for f in context_keys},"experiments":experiments,
            "note":"M15 target only. Context closes at or before origin; strict continuity, same-source within each context window and freshness. Each experiment has its own matched V1 comparator and split; do not rank across different subsets. Historical candle revisions/arrival timing are not replayed. No live signals or promotion."}
