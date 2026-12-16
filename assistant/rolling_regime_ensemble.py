"""V26.7 prospective regime-conditioned mixture, with conservative shrinkage."""
from math import exp,isfinite
from assistant.rolling_forecast import MODELS
from assistant.rolling_regime import VERSION
KEY="ROLLING_REGIME"
MIN_N=30
MIN_DATES=5
MAX_N=120
def select(current,learning,rows):
    regime=learning.get("regime") or {}
    label=regime.get("label")
    sample=[];end=None
    for o,t,p,a,r,meta in rows:
        prior=(meta or {}).get("regime") or {}
        if label in (None,"UNKNOWN") or regime.get("version")!=VERSION or prior.get("version")!=VERSION or prior.get("label")!=label:continue
        if not all(k in p for k in MODELS) or not all(isfinite(x) and x>0 for x in (a,r,*(p[k] for k in MODELS))):continue
        if end is not None and t>end:continue
        sample.append((o,p,a,r));end=o
        if len(sample)>=MAX_N:break
    n=len(sample);days=len({o.date() for o,_,_,_ in sample})
    global_weights=learning["weights"]
    w=dict(global_weights)
    local=None;strength=0.
    if n>=MIN_N and days>=MIN_DATES:
        mass=sum(.97**i for i in range(n))
        losses={k:sum(.97**i*min(200,10000*abs(p[k]-a)/r) for i,(_,p,a,r) in enumerate(sample))/mass for k in MODELS}
        best=min(losses.values())
        raw={k:exp(-(v-best)/5) for k,v in losses.items()}
        local={k:.02+.94*v/sum(raw.values()) for k,v in raw.items()}
        strength=min(.8,n/(n+60))
        w={k:(1-strength)*global_weights[k]+strength*local[k] for k in MODELS}
    price=sum(current[k]*w[k] for k in MODELS)
    return price,dict(version="v26-regime-ensemble-r1",regime=label,n=n,dates=days,minimum_n=MIN_N,minimum_dates=MIN_DATES,
      status="REGIME_ADAPTIVE" if local else "GLOBAL_FALLBACK",weights=w,global_weights=global_weights,local_weights=local,local_strength=strength)
