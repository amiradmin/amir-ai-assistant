"""V20 descriptive drift checks; no automatic policy or training changes."""
from collections import Counter
from math import isfinite,log,sqrt
from statistics import mean,pstdev
VERSION="v20-r1"
def check(name,status,**kw):return dict(name=name,status=status,**kw)
def volatility(bars):
    returns=[10000*log(b["close"]/a["close"]) for a,b in zip(bars,bars[1:]) if b["time"]-a["time"]==900 and all(v["source"]=="ea_utc" and isfinite(v["close"]) and v["close"]>0 for v in (a,b))]
    if len(returns)<240:return check("volatility","INSUFFICIENT_EVIDENCE",n=len(returns),required=240)
    old=pstdev(returns[-240:-48]);new=pstdev(returns[-48:])
    ratio=new/old if old>0 else None
    return check("volatility","INSUFFICIENT_EVIDENCE" if ratio is None else "DRIFT" if ratio>=1.8 or ratio<=.55 else "STABLE",
        n=240,recent_bps=new,baseline_bps=old,ratio=ratio)
def regimes(values):
    if len(values)<240:return check("regime","INSUFFICIENT_EVIDENCE",n=len(values),required=240)
    old=Counter(values[-240:-48]);new=Counter(values[-48:])
    distance=.5*sum(abs(old[k]/192-new[k]/48) for k in old.keys()|new.keys())
    return check("regime","DRIFT" if distance>=.35 else "STABLE",n=240,distance=distance,
        baseline={k:v/192 for k,v in old.items()},recent={k:v/48 for k,v in new.items()})
def errors(rows,key):
    # Fixed horizon +75m, nonoverlapping origins selected before errors.
    values=[];end=None
    for o,t,r,p,a in rows:
        if end is not None and o<end:continue
        end=t
        v=p.get(key)
        if not all(isinstance(z,(int,float)) and isfinite(z) and z>0 for z in (r,a,v)):continue
        values.append((10000*abs(v-a)/r,10000*abs(r-a)/r))
    if len(values)<120:return check(key,"INSUFFICIENT_EVIDENCE",n=len(values),required=120)
    old=values[-120:-30];new=values[-30:]
    a,b=mean(v[0] for v in old),mean(v[0] for v in new)
    excess_old=mean(v[0]-v[1] for v in old);excess_new=mean(v[0]-v[1] for v in new)
    drift=b>=1.5*a and b-a>=3 and excess_new-excess_old>=3
    return check(key,"DRIFT" if drift else "STABLE",n=120,baseline_mae_bps=a,recent_mae_bps=b,
        baseline_excess_bps=excess_old,recent_excess_bps=excess_new)
def strategy(key,values):
    values=[v for v in values if isfinite(v)]
    if len(values)<60:return check(key,"INSUFFICIENT_EVIDENCE",n=len(values),required=60)
    old=mean(values[-60:-20]);new=mean(values[-20:])
    return check(key,"DRIFT" if new<0 and old-new>=5 else "STABLE",n=60,baseline_net_bps=old,recent_net_bps=new)
