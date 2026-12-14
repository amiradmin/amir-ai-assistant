"""Research-only Kalman grid search with chronological validation and embargo."""
from itertools import product
from math import isfinite
from assistant.kalman import estimate_trend
from assistant.kalman_backtest import summarize

def optimize(bars, step):
    segments=[]
    for b in bars:
        if b.get("source") not in ("ea_utc","historical_csv") or not isfinite(b["close"]) or b["close"]<=0:
            segments.append([])
            continue
        if not segments or not segments[-1] or b["time"]-segments[-1][-1]["time"]!=step or b["source"]!=segments[-1][-1]["source"]:
            segments.append([])
        segments[-1].append(b)
    origins=[(seg,i) for seg in segments for i in range(19,len(seg)-5)]
    if len(origins)<200:
        return {"status":"INSUFFICIENT_DATA","origins":len(origins)}
    split=origins[int(len(origins)*.8)][0][origins[int(len(origins)*.8)][1]]["time"]+step
    # Fixed validation blocks with purged targets, then a final chronological holdout.
    cuts=[origins[int(len(origins)*f)][0][origins[int(len(origins)*f)][1]]["time"]+step for f in (.4,.6,.8)]
    def rows(config):
        q,r,window,damping=config
        result=[]
        for seg,i in origins:
            k=estimate_trend(seg[max(0,i-window+1):i+1],step,process_variance=q,measurement_variance=r)[-1]
            ref=seg[i]["close"]
            predictions=[k["filtered_price"]*(1+sum(damping**j for j in range(1,h+1))*k["slope_bps_per_bar"]/10000) for h in range(1,6)]
            if not all(isfinite(p) and p>0 for p in predictions):
                return None
            result.append([(seg[i]["time"]+step,seg[i+h]["time"]+step,p,seg[i+h]["close"],ref) for h,p in enumerate(predictions,1)])
        return result
    def score(items):
        return sum(abs(p-a) for group in items for _,_,p,a,_ in group)/(5*len(items)) if items else None
    def selection(items):
        blocks=[[g for g in items if g[0][0]>=lo and g[-1][1]<hi] for lo,hi in zip(cuts,cuts[1:])]
        if any(len(block)<30 for block in blocks):
            return None
        return sum(score(block) for block in blocks)/len(blocks)
    configs=list(product((1e-10,1e-9,1e-8),(1e-6,1e-5),(60,180),(.5,1.0)))
    ranked=[]
    for config in configs:
        data=rows(config)
        value=selection(data) if data else None
        if value is not None:
            ranked.append((value,config))
    if not ranked:
        return {"status":"INSUFFICIENT_VALIDATION","origins":len(origins)}
    ranked.sort()
    best=ranked[0][1]
    def report(config):
        data=rows(config)
        test=[g for g in data if g[0][0]>=split] if data else []
        return {"config":dict(zip(("q","r","window","damping"),config)),
                "holdout":[summarize([g[h] for g in test],step) for h in range(5)],
                "holdout_mae":score(test)}
    winner=report(best)
    default=report((1e-8,1e-6,180,1.0))
    baseline=sum(v["baseline_mae"] for v in winner["holdout"])/5
    return {"status":"RESEARCH_ONLY","origins":len(origins),"candidates":len(ranked),"holdout_start":split,
            "validation_mae":ranked[0][0],"winner":winner,"default":default,"baseline_mae":baseline,
            "beats_baseline":winner["holdout_mae"]<baseline,"beats_default":winner["holdout_mae"]<default["holdout_mae"]}
