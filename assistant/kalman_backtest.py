"""Historical replay of the exact 180-bar five-horizon outlook; no live ledger writes."""
from math import isfinite
from assistant.kalman import estimate_trend

def replay(bars, step):
    rows = [[] for _ in range(5)]
    segment = []
    previous = None
    for b in bars:
        valid = b.get("source") in ("ea_utc","historical_csv") and isfinite(b["close"]) and b["close"]>0
        if not valid or (previous and (b["time"]-previous["time"]!=step or b["source"]!=previous["source"])):
            segment=[]
        if valid:
            segment.append(b)
        previous=b if valid else None
        # Outcomes enter only after their own close. Each origin uses at most 180 prior candles.
        if len(segment)<21:
            continue
        for h in range(1,6):
            if len(segment)<20+h:
                continue
            origin=segment[-h-1]
            history=segment[max(0,len(segment)-h-180):-h]
            k=estimate_trend(history,step)[-1]
            if not k["ready"]:
                continue
            predicted=k["filtered_price"]*(1+h*k["slope_bps_per_bar"]/10000)
            if isfinite(predicted) and predicted>0:
                rows[h-1].append((origin["time"]+step,b["time"]+step,predicted,b["close"],origin["close"]))
    return rows

def sign(x):
    return (x>0)-(x<0)

def summarize(rows,step):
    if not rows:
        return {"n":0,"accuracy":None,"mae":None,"baseline_mae":None,"mape":None,"directions":{},"calibration":None}
    n=len(rows)
    hits=[sign(p-r)==sign(a-r) for _,_,p,a,r in rows]
    groups={}
    for d in (-1,1):
        subset=[hit for (_,_,p,a,r),hit in zip(rows,hits) if sign(p-r)==d]
        groups[str(d)]={"samples":len(subset),"accuracy":100*sum(subset)/len(subset) if subset else None}
    # Chronological 60/40 calibration/validation; only training targets closed at split.
    cutoff=rows[int(n*.6)][0]
    train=[row for row in rows if row[1]<=cutoff and row[0]<cutoff]
    test=[row for row in rows if row[0]>=cutoff]
    probs={}
    for d in (-1,1):
        subset=[sign(a-r)==d for _,_,p,a,r in train if sign(p-r)==d]
        if len(subset)>=30:
            probs[d]=(sum(subset)+1)/(len(subset)+2)
    scored=[(probs[sign(p-r)],float(sign(a-r)==sign(p-r))) for _,_,p,a,r in test if sign(p-r) in probs]
    calibration={"train_n":len(train),"test_n":len(test),"scored_n":len(scored),
                 "brier":sum((p-y)**2 for p,y in scored)/len(scored) if scored else None,
                 "baseline_brier":sum((.5-y)**2 for p,y in scored)/len(scored) if scored else None,
                 "probabilities":{str(d):100*p for d,p in probs.items()},
                 "observed_hit_rate":100*sum(y for p,y in scored)/len(scored) if scored else None}
    return {"n":n,"accuracy":100*sum(hits)/n,"mae":sum(abs(p-a) for _,_,p,a,r in rows)/n,
            "baseline_mae":sum(abs(r-a) for _,_,p,a,r in rows)/n,
            "mape":100*sum(abs(p-a)/a for _,_,p,a,r in rows)/n,"directions":groups,"calibration":calibration}
