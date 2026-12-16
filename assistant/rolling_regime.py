"""V26.5 causal M1 market regime labels; fixed research rules."""
from math import log,sqrt
from statistics import mean
VERSION="v26-regime-r1"
def classify(history):
    if len(history)<60:return {"version":VERSION,"label":"UNKNOWN"}
    returns=[10000*log(b["close"]/a["close"]) for a,b in zip(history[-60:],history[-59:])]
    recent=returns[-15:];older=returns[:-15]
    rms=lambda r:sqrt(mean([x*x for x in r]))
    base=rms(older);current=rms(recent)
    ratio=current/base if base>1e-9 else None
    distance=sum(abs(x) for x in recent)
    efficiency=abs(sum(recent))/distance if distance>1e-9 else 0.
    if ratio is not None and ratio>=1.5:label="HIGH_VOLATILITY"
    elif ratio is not None and ratio<=.6:label="COMPRESSION"
    elif efficiency>=.4:label="TREND_UP" if sum(recent)>0 else "TREND_DOWN"
    else:label="RANGE"
    return dict(version=VERSION,label=label,volatility_ratio=ratio,efficiency=efficiency,recent_rms_bps=current)
