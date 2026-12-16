"""V26.6 prospective horizon-specific selector, baseline fallback."""
from math import isfinite
KEY="ROLLING_HORIZON"
MIN_N=30
MIN_DATES=5
EXPERTS=("ROLLING_KALMAN","ROLLING_ADAPTIVE","ROLLING_LEARNED","ROLLING_RIDGE")
def choose(current,learning,rows):
    # rows newest first: origin,target,predictions,actual,reference,learning.
    candidates=[]
    for k in EXPERTS:
        if k not in current:continue
        if k=="ROLLING_LEARNED" and learning.get("n",0)<30:continue
        artifact=learning.get("ridge_artifact")
        if k=="ROLLING_RIDGE" and not artifact:continue
        sample=[];end=None
        for o,t,p,a,r,meta in rows:
            meta=meta or {}
            if k not in p or "LAST_PRICE" not in p or not all(isfinite(x) and x>0 for x in (a,r,p[k],p["LAST_PRICE"])):continue
            if k=="ROLLING_RIDGE" and meta.get("ridge_artifact")!=artifact:continue
            if k=="ROLLING_LEARNED" and meta.get("n",0)<30:continue
            if end is not None and t>end:continue
            sample.append((o,p[k],p["LAST_PRICE"],a,r));end=o
            if len(sample)>=120:break
        n=len(sample);days=len({v[0].date() for v in sample})
        if not n:continue
        mae=sum(abs(p-a)/r*10000 for _,p,b,a,r in sample)/n
        base=sum(abs(b-a)/r*10000 for _,p,b,a,r in sample)/n
        direction=sum((p>r)-(p<r)==(a>r)-(a<r) for _,p,b,a,r in sample)/n
        gain=1-mae/base if base>0 else None
        eligible=n>=MIN_N and days>=MIN_DATES and gain is not None and gain>=.01 and direction>=.5
        candidates.append(dict(model=k,n=n,dates=days,mae_bps=mae,baseline_mae_bps=base,direction_accuracy=direction,relative_improvement=gain,eligible=eligible))
    # Relative skill against each expert's own matched baseline, not raw unmatched MAE.
    eligible=[c for c in candidates if c["eligible"]]
    winner=max(eligible,key=lambda c:(c["relative_improvement"],c["direction_accuracy"],c["n"],c["model"])) if eligible else None
    selected=winner["model"] if winner else "LAST_PRICE"
    return current[selected],dict(version="v26-horizon-r1",selected=selected,status="QUALIFIED_EXPERT" if winner else "BASELINE_FALLBACK",candidates=candidates,minimum_n=MIN_N,minimum_dates=MIN_DATES)
