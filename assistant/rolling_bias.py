"""V26.8 causal, bounded signed-error correction of the regime ensemble."""
from math import isfinite
KEY="ROLLING_CORRECTED"
BASE="ROLLING_REGIME"
def correct(current,learning,rows):
    state=learning["regime_ensemble"]["status"]
    regime=learning["regime_ensemble"]["regime"]
    sample=[];end=None
    for o,t,p,a,r,meta in rows:
        prior=(meta or {}).get("regime_ensemble") or {}
        if prior.get("version")!="v26-regime-ensemble-r1" or prior.get("status")!=state:continue
        if state=="REGIME_ADAPTIVE" and prior.get("regime")!=regime:continue
        if BASE not in p or not all(isfinite(x) and x>0 for x in (a,r,p[BASE])):continue
        if end is not None and t>end:continue
        sample.append((o,10000*(a-p[BASE])/r));end=o
        if len(sample)>=120:break
    n=len(sample);days=len({o.date() for o,e in sample})
    raw=sum(.97**i*max(-100,min(100,e)) for i,(_,e) in enumerate(sample))/sum(.97**i for i in range(n)) if n else 0.
    # Shrink, bound and require five distinct dates before applying corrections.
    active=n>=30 and days>=5
    adjustment=max(-10,min(10,raw*n/(n+60))) if active else 0.
    price=max(current["LAST_PRICE"]*.001,current[BASE]+current["LAST_PRICE"]*adjustment/10000)
    return price,dict(version="v26-bias-r1",status="CORRECTING" if active else "BASE_FALLBACK",base=BASE,n=n,dates=days,minimum_n=30,minimum_dates=5,raw_bias_bps=raw,adjustment_bps=adjustment,base_state=state,regime=regime)
