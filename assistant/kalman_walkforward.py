"""Expanding-window directional evaluation; fixed non-overlapping test blocks."""
from collections import Counter
import numpy as np
from assistant.kalman_directional import features,evaluate_samples
from assistant.kalman_learning import eligible_windows
from assistant.kalman_market_features import groups_with_reason,GROUPS
from assistant.kalman_regime import classify

def summarize(folds,name):
    out=[]
    for h in range(1,6):
        rows=[next((r for r in f["models"][name].get("stats",[]) if r["horizon"]==h and "brier" in r),None) for f in folds]
        rows=[r for r in rows if r is not None]
        if not rows:
            continue
        n=sum(r["policy"]["n"] for r in rows)
        signals=sum(r["policy"]["signals"] for r in rows)
        def weighted(key):
            return sum(r[key]*r["policy"]["n"] for r in rows)/n
        net=sum(r["policy"]["mean_net_bps_per_origin"]*r["policy"]["n"] for r in rows)
        active_correct=sum((r["policy"]["directional_accuracy"] or 0)*r["policy"]["signals"] for r in rows)
        wins=sum(r["brier"]<r["baseline_brier"] for r in rows)
        positive=sum(r["policy"]["mean_net_bps_per_origin"]>0 for r in rows)
        negative=sum(r["policy"]["mean_net_bps_per_origin"]<0 for r in rows)
        # Conservative descriptive gate, not a significance test or promotion.
        passes=len(rows)==5 and wins>=4 and positive>=4 and negative==0 and signals>=100 and net>0
        out.append({"horizon":h,"folds":len(rows),"n":n,"brier":weighted("brier"),
                    "baseline_brier":weighted("baseline_brier"),"binary_accuracy":weighted("binary_accuracy"),
                    "signals":signals,"coverage":signals/n,"active_accuracy":active_correct/signals if signals else None,
                    "mean_net_bps_per_origin":net/n,"mean_net_bps_per_signal":net/signals if signals else None,
                    "baseline_wins":wins,"positive_folds":positive,"negative_folds":negative,
                    "first_brier_gap":rows[0]["brier"]-rows[0]["baseline_brier"],
                    "last_brier_gap":rows[-1]["brier"]-rows[-1]["baseline_brier"],
                    "worst_fold_net_bps_per_origin":min(r["policy"]["mean_net_bps_per_origin"] for r in rows),
                    "research_gate":"PASS_DESCRIPTIVE" if passes else "REJECT"})
    return out

def evaluate(bars,step,cost_bps=2.0):
    data=[]
    for history,future in eligible_windows(bars,step,adaptive=step==900,short_m15=step==900):
        x=features(history,step)
        if x is None:
            continue
        original,_=groups_with_reason(history,step)
        short,_=groups_with_reason(history,step,short=True)
        if original is None or short is None:
            continue
        origin=history[-1]["time"]+step
        target=future[-1]["time"]+step
        y=10000*(np.array([b["close"] for b in future])/history[-1]["close"]-1)
        data.append((origin,target,{"V1":x,"ORIGINAL":np.concatenate([x]+[original[k] for k in GROUPS]),
                                    "SHORT":np.concatenate([x]+[short[k] for k in GROUPS])},y,classify(history,step)["regime"]))
    n=len(data)
    if n<3000:
        return {"status":"INSUFFICIENT_DATA","samples":n,"minimum":3000}
    names=("V1","ORIGINAL","SHORT")
    folds=[]
    # First half reserved for initial fit/calibration/validation.
    # Five consecutive 10% test blocks, purge labels crossing each boundary.
    for i in range(5):
        start=int(n*(5+i)/10)
        end=int(n*(6+i)/10)
        c=data[start][0]
        stop=data[end][0] if end<n else data[-1][1]+1
        a=data[int(start*.6)][0]
        b=data[int(start*.8)][0]
        rows=[r for r in data[:end] if r[0]<c or r[1]<=stop]
        models={}
        for name in names:
            models[name]=evaluate_samples([(o,t,x[name],y) for o,t,x,y,g in rows],cost_bps,split=(a,b,c))
        test_rows=[r for r in rows if r[0]>=c]
        folds.append({"fold":i+1,"test_start":int(c),"test_end_exclusive":int(stop),
                      "test_n":len(test_rows),"purged_test_origins":end-start-len(test_rows),
                      "regime_distribution":dict(Counter(r[4] for r in test_rows)),"models":models})
    return {"status":"RESEARCH_ONLY","version":"walk-forward-v1","samples":n,
            "cost_bps":cost_bps,"folds":folds,"summary":{name:summarize(folds,name) for name in names},
            "note":"Matched OHLCV origins only. Expanding history, separate fit/calibration/validation, five disjoint purged test blocks. Previous completed test periods can enter later training. Descriptive gate is not statistical proof. Overlapping outcomes within folds, assumed costs and historical revisions are not executable P&L. No live promotion."}
