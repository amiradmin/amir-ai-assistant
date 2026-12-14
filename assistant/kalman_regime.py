"""Causal rule-based market regimes and paired chronological research."""
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman import estimate_trend
from assistant.kalman_learning import eligible_windows, extract_features

REGIMES=("BULLISH_TREND","BEARISH_TREND","RANGE_BOUND","HIGH_VOLATILITY","VOLATILITY_COMPRESSION")
VERSION="regime-v2"

def regime_profile(step):
    return (24,6,16) if step==900 else (40,10,20)

def classify(history,step,profile=None):
    minimum,short_window,trend_window=profile or regime_profile(step)
    bars=history[-minimum:]
    available=0
    previous=None
    for b in reversed(bars):
        if b.get("source") not in ("ea_utc","historical_csv") or not np.isfinite(b["close"]) or b["close"]<=0:
            break
        if previous is not None and (previous["time"]-b["time"]!=step or previous["source"]!=b["source"]):
            break
        available+=1
        previous=b
    diagnostics={"version":VERSION,"available":available,"required":minimum,
                 "recent_window":short_window,"reference_window":minimum-1-short_window,"trend_window":trend_window}
    if len(bars)<minimum:
        return dict(diagnostics,regime="INSUFFICIENT_HISTORY")
    if any(b.get("source") not in ("ea_utc","historical_csv") or not np.isfinite(b["close"]) or b["close"]<=0 for b in bars):
        return dict(diagnostics,regime="INVALID_DATA")
    if any(b["time"]-a["time"]!=step or b["source"]!=a["source"] for a,b in zip(bars,bars[1:])):
        return dict(diagnostics,regime="DATA_GAP")
    ret=np.diff(np.log([b["close"] for b in bars]))
    short=float(np.std(ret[-short_window:]))
    long=float(np.std(ret[:-short_window]))
    ratio=short/max(long,1e-8)
    path=ret[-trend_window:]
    efficiency=float(abs(path.sum())/max(np.abs(path).sum(),1e-12))
    net=float(path.sum())
    trend="UP" if net>0 else "DOWN" if net<0 else "FLAT"
    if short<1e-8 and long<1e-8:
        regime="RANGE_BOUND" if abs(net)<1e-8 else ("BULLISH_TREND" if net>0 else "BEARISH_TREND")
    elif ratio>=1.5:
        regime="HIGH_VOLATILITY"
    elif ratio<=.6:
        regime="VOLATILITY_COMPRESSION"
    elif efficiency>=.35 and net!=0:
        regime="BULLISH_TREND" if net>0 else "BEARISH_TREND"
    else:
        regime="RANGE_BOUND"
    return {**diagnostics,"regime":regime,"trend":trend,"efficiency":efficiency,
            "volatility_ratio":ratio,"recent_volatility_bps":short*10000,
            "reference_volatility_bps":long*10000,"net_return_bps":net*10000,
            "origin":bars[-1]["time"]+step}

def evaluate(bars,step):
    samples=[]
    short_m15=step==900
    for history,future in eligible_windows(bars,step,adaptive=short_m15,short_m15=short_m15):
        state=classify(history,step)
        if state["regime"] not in REGIMES:
            continue
        x=extract_features(history,step,adaptive=short_m15,short_m15=short_m15)
        if x is None or not np.isfinite(x).all():
            continue
        k=estimate_trend(history,step)[-1]
        ref=history[-1]["close"]
        fixed=[k["filtered_price"]*(1+h*k["slope_bps_per_bar"]/10000) for h in range(1,6)]
        if not all(np.isfinite(p) and p>0 for p in fixed):
            continue
        samples.append((state["origin"],future[-1]["time"]+step,state["regime"],x,ref,fixed,[b["close"] for b in future]))
    n=len(samples)
    if n<300:
        return {"status":"INSUFFICIENT_DATA","samples":n,"version":VERSION}
    cutoff=samples[int(n*.7)][0]
    train=[s for s in samples if s[0]<cutoff and s[1]<=cutoff]
    test=[s for s in samples if s[0]>=cutoff]
    if min(len(train),len(test))<50:
        return {"status":"INSUFFICIENT_SPLITS","samples":n,"version":VERSION}
    def arrays(rows):
        return np.array([s[3] for s in rows]),np.array([s[4] for s in rows]),np.array([s[6] for s in rows])
    x,ref,y=arrays(train)
    model=make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x,10000*np.log(y/ref[:,None]))
    x,ref,truth=arrays(test)
    ridge=ref[:,None]*np.exp(np.clip(model.predict(x),-1000,1000)/10000)
    fixed=np.array([s[5] for s in test])
    labels=np.array([s[2] for s in test])
    groups=[]
    for regime in REGIMES:
        mask=labels==regime
        count=int(mask.sum())
        stats=[]
        if count:
            for i in range(5):
                actual=truth[mask,i]; r=ref[mask]
                def metrics(p):
                    return {"mae":float(np.mean(abs(p-actual))),"accuracy":float(100*np.mean(np.sign(p-r)==np.sign(actual-r)))}
                stats.append({"horizon":i+1,"fixed":metrics(fixed[mask,i]),"ridge":metrics(ridge[mask,i]),
                              "baseline_mae":float(np.mean(abs(r-actual)))})
        groups.append({"regime":regime,"n":count,"sufficient":count>=30,"stats":stats})
    return {"status":"RESEARCH_ONLY","version":VERSION,"samples":n,"train_n":len(train),"test_n":len(test),
            "holdout_start":cutoff,"groups":groups,"minimum_group_samples":30,"profile":{"minimum":regime_profile(step)[0],"recent_window":regime_profile(step)[1],"trend_window":regime_profile(step)[2]},
            "note":"Fixed Kalman versus independently fitted research Ridge; not saved live Ridge performance."}
