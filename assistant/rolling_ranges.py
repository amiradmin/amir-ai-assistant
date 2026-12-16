"""V26.9 issuance-time empirical intervals and prospective coverage diagnostics."""
from math import ceil,isfinite
VERSION="v26-range-r1"
LEVEL=.8
MIN_N=30
def signature(k,m):
    m=m or {}
    if k=="ROLLING_RIDGE":return (m.get("ridge_artifact"),)
    if k=="ROLLING_LEARNED":return (m.get("n",0)>=30,)
    if k=="ROLLING_HORIZON":return ((m.get("horizon_selector") or {}).get("selected"),)
    if k=="ROLLING_REGIME":
        z=m.get("regime_ensemble") or {}
        return (z.get("version"),z.get("status"),z.get("regime") if z.get("status")=="REGIME_ADAPTIVE" else None,m.get("n",0)>=30)
    if k=="ROLLING_CORRECTED":
        z=m.get("bias_correction") or {}
        return (z.get("version"),z.get("status"),z.get("base_state"),z.get("regime") if z.get("base_state")=="REGIME_ADAPTIVE" else None,m.get("n",0)>=30)
    return ()
def calibrate(current,reference,learning,rows):
    result={}
    for k,p in current.items():
        errors=[];end=None
        sig=signature(k,learning)
        for o,t,pred,a,r,meta in rows:
            if k not in pred or signature(k,meta)!=sig:continue
            if not all(isfinite(x) and x>0 for x in (a,r,pred[k])):continue
            if end is not None and t>end:continue
            errors.append(abs(a-pred[k])/r);end=o
            if len(errors)>=120:break
        n=len(errors)
        z=dict(version=VERSION,n=n,minimum=MIN_N,nominal_level=LEVEL)
        if n>=MIN_N:
            q=sorted(errors)[min(n-1,ceil(LEVEL*(n+1))-1)]*reference
            z.update(lower=max(0,p-q),upper=p+q)
        result[k]=z
    return result
def coverage(rows,key):
    # API rows: origin,horizon,target,issued_at,reference,predictions,actual,learning,evaluated_at.
    # Greedy latest-first disjoint windows; no reconstruction of old bounds.
    samples=[];end=None
    for r in sorted(rows,key=lambda r:r[0],reverse=True):
        z=((r[7] or {}).get("issued_ranges") or {}).get(key) or {}
        if z.get("version")!=VERSION or r[6] is None or r[8] is None or r[8]<r[2]:continue
        lo,hi=z.get("lower"),z.get("upper")
        if lo is None or hi is None or not all(isfinite(x) for x in (lo,hi,r[6],r[4])) or hi<lo or r[4]<=0:continue
        if end is not None and r[2]>end:continue
        samples.append((r,lo,hi));end=r[0]
    n=len(samples)
    inside=sum(lo<=r[6]<=hi for r,lo,hi in samples)
    return dict(n=n,dates=len({r[0].date() for r,_,_ in samples}),inside=inside,below=sum(r[6]<lo for r,lo,hi in samples),above=sum(r[6]>hi for r,lo,hi in samples),coverage=inside/n if n else None,nominal_level=LEVEL,mean_width_bps=sum(10000*(hi-lo)/r[4] for r,lo,hi in samples)/n if n else None)
