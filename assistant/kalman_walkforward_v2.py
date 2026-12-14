"""Walk-forward V2: expanded matched experiments and dependence-aware diagnostics."""
import numpy as np
from assistant.kalman_directional import features,evaluate_samples,score
from assistant.kalman_learning import eligible_windows
from assistant.kalman_market_features import groups_with_reason,GROUPS
from assistant.kalman_multiframe import context_index,lookup,STEPS
from assistant.kalman_regime import classify
from assistant.kalman_walkforward import summarize

CONFIGS={"ADAPTIVE":("SHORT",),"M1":("M1",),"M5":("M5",),"H1_SHORT":("H1_SHORT",),
         "M5_H1_SHORT":("M5","H1_SHORT"),"ADAPTIVE_M5_H1":("SHORT","M5","H1_SHORT")}

def nonoverlap(origins,actions,horizon,step):
    selected=np.zeros(len(actions),dtype=int)
    until=-1
    for i,(t,a) in enumerate(zip(origins,actions)):
        if a and t>=until:
            selected[i]=a
            until=t+horizon*step
    return selected

def interval(values,origins,step):
    # Resample contiguous time blocks, preserving within-day dependence.
    # Sensitivity to longer dependence is reported separately.
    result={}
    for days in (1,5):
        bucket=origins//(86400*days)
        keys=np.unique(bucket)
        if len(keys)<10:
            result[str(days)]={"blocks":len(keys),"interval":None}
            continue
        sums=np.array([values[bucket==k].sum() for k in keys])
        counts=np.array([(bucket==k).sum() for k in keys])
        rng=np.random.default_rng(42)
        draw=rng.integers(0,len(keys),size=(1000,len(keys)))
        means=sums[draw].sum(axis=1)/counts[draw].sum(axis=1)
        result[str(days)]={"blocks":len(keys),"interval":np.quantile(means,[.025,.975]).tolist()}
    return result

def diagnostics(records,h,step,cost):
    if not records:
        return None
    origins=np.concatenate([r[0] for r in records])
    p=np.concatenate([r[1] for r in records])
    base=np.concatenate([r[2] for r in records])
    actions=np.concatenate([r[3] for r in records])
    returns=np.concatenate([r[4] for r in records])
    regimes=np.concatenate([r[5] for r in records])
    active=nonoverlap(origins,actions,h,step)
    net=active*returns-cost*(active!=0)
    y=(returns>0).astype(float)
    def subgroup(mask):
        return score(active[mask],returns[mask],cost)
    return {"nonoverlap":score(active,returns,cost),
            "cost_sensitivity":[{"cost_bps":c,**score(active,returns,c)} for c in sorted(set([0.,1.,2.,5.,10.,float(cost)]))],
            "buy":subgroup(active==1) if np.any(active==1) else None,
            "sell":subgroup(active==-1) if np.any(active==-1) else None,
            "regimes":{str(g):subgroup(regimes==g) for g in np.unique(regimes)},
            "net_interval_by_block_days":interval(net,origins,step),
            "brier_gap_interval_by_block_days":interval((p-y)**2-(base-y)**2,origins,step)}

def build_samples(primary,contexts,experiment="ADAPTIVE"):
    keys=CONFIGS[experiment]
    indexes={}
    for key in keys:
        if key=="SHORT":
            continue
        f=key.split("_")[0]
        indexes[key]=context_index(contexts.get(f,[]),STEPS[f],(16,4,10) if key=="H1_SHORT" else None)
    all_data=[]
    for history,future in eligible_windows(primary,900,adaptive=True,short_m15=True):
        x=features(history,900)
        if x is None:
            continue
        o=history[-1]["time"]+900
        t=future[-1]["time"]+900
        y=10000*(np.array([b["close"] for b in future])/history[-1]["close"]-1)
        extra=[]
        for key in keys:
            if key=="SHORT":
                g,_=groups_with_reason(history,900,short=True)
                v=np.concatenate([g[k] for k in GROUPS]) if g is not None else None
            else:
                v,_=lookup(indexes[key],o,STEPS[key.split("_")[0]])
            if v is None:
                break
            extra.append(v)
        enhanced=np.concatenate([x]+extra) if len(extra)==len(keys) else None
        all_data.append((o,t,x,enhanced,y,classify(history,900)["regime"]))
    return all_data

def evaluate(primary,contexts,cost=2.,experiment="ADAPTIVE"):
    all_data=build_samples(primary,contexts,experiment)
    n=len(all_data)
    matched=sum(r[3] is not None for r in all_data)
    if n<3000 or matched<1000:
        return {"status":"INSUFFICIENT_DATA","samples":matched,"primary_samples":n,"experiment":experiment}
    folds=[]
    records={name:{h:[] for h in range(1,6)} for name in ("V1","ENHANCED")}
    for i in range(5):
        start=int(n*(5+i)/10); end=int(n*(6+i)/10)
        c=all_data[start][0]
        stop=all_data[end][0] if end<n else all_data[-1][1]+1
        a=all_data[int(start*.6)][0]; b=all_data[int(start*.8)][0]
        rows=[r for r in all_data[:end] if r[3] is not None and (r[0]<c or r[1]<=stop)]
        test_rows=[r for r in rows if r[0]>=c]
        labels=np.array([r[5] for r in test_rows])
        models={}
        for name,col in (("V1",2),("ENHANCED",3)):
            def observe(h,o,p,base,actions,ret):
                records[name][h].append((o.copy(),p.copy(),np.full(len(o),base),actions.copy(),ret.copy(),labels.copy()))
            models[name]=evaluate_samples([(r[0],r[1],r[col],r[4]) for r in rows],cost,split=(a,b,c),observer=observe)
        folds.append({"fold":i+1,"test_start":int(c),"test_end":int(stop),"test_n":len(test_rows),"models":models})
    summary={}
    for name in records:
        summary[name]=summarize(folds,name)
        for row in summary[name]:
            row["diagnostics"]=diagnostics(records[name][row["horizon"]],row["horizon"],900,cost)
    return {"status":"RESEARCH_ONLY","version":"walk-forward-v2","experiment":experiment,"samples":matched,
            "primary_samples":n,"folds":folds,"summary":summary,"cost_bps":cost,
            "note":"Common M15 chronological boundaries, matched comparator per experiment. Non-overlap is greedy within each horizon, not across horizons. Cost sensitivity reprices fixed signals without retuning. Approximate 95% UTC calendar block bootstrap intervals (1 and 5 days), conditional on fitted policies; no multiple-testing correction. Research gate remains V1 descriptive and uses overlapping observations. No live promotion."}
