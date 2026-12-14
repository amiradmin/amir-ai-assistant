"""Paired fixed/adaptive Kalman research, with past-only volatility scaling."""
from math import isfinite, log, exp, sqrt
import numpy as np
from assistant.kalman import estimate_trend
from assistant.kalman_learning import eligible_windows

def evaluate(bars,step):
    samples=[]
    for history,future in eligible_windows(bars,step):
        fixed=estimate_trend(history,step)[-1]
        adaptive=estimate_trend(history,step,adaptive_noise=True)[-1]
        ref=history[-1]["close"]
        vol=max(1e-6,float(np.std(np.diff(np.log([b["close"] for b in history[-21:]])))))
        def predict(k):
            return [k["filtered_price"]*(1+h*k["slope_bps_per_bar"]/10000) for h in range(1,6)]
        f,a=predict(fixed),predict(adaptive)
        if not all(isfinite(p) and p>0 for p in f+a):
            continue
        samples.append((history[-1]["time"]+step,future[-1]["time"]+step,ref,f,a,[b["close"] for b in future],vol))
    n=len(samples)
    if n<300:
        return {"status":"INSUFFICIENT_DATA","samples":n}
    split=samples[int(n*.65)][0]
    cal=[s for s in samples if s[1]<=split and s[0]<split]
    test=[s for s in samples if s[0]>=split]
    if min(len(cal),len(test))<50:
        return {"status":"INSUFFICIENT_SPLITS","samples":n}
    def quantile(v):
        return float(np.sort(v)[min(len(v)-1,int(np.ceil(.8*(len(v)+1)))-1)])
    stats=[]
    for h in range(5):
        errors=np.array([abs(log(s[5][h]/s[4][h])) for s in cal])
        scale=np.array([s[6] for s in cal])
        static=quantile(errors)
        scaled=quantile(errors/scale)
        f=np.array([s[3][h] for s in test]); a=np.array([s[4][h] for s in test])
        truth=np.array([s[5][h] for s in test]); ref=np.array([s[2] for s in test])
        vol=np.array([s[6] for s in test]); err=np.abs(np.log(truth/a))
        stats.append({"horizon":h+1,"n":len(test),
            "fixed_mae":float(np.mean(abs(f-truth))),"adaptive_mae":float(np.mean(abs(a-truth))),
            "baseline_mae":float(np.mean(abs(ref-truth))),
            "fixed_accuracy":float(100*np.mean(np.sign(f-ref)==np.sign(truth-ref))),
            "adaptive_accuracy":float(100*np.mean(np.sign(a-ref)==np.sign(truth-ref))),
            "static_coverage":float(np.mean(err<=static)),
            "volatility_coverage":float(np.mean(err<=scaled*vol)),
            "static_mean_width":float(np.mean(a*(np.exp(static)-np.exp(-static)))),
            "volatility_mean_width":float(np.mean(a*(np.exp(scaled*vol)-np.exp(-scaled*vol)))),
            "static_radius":static,"volatility_multiplier":scaled})
    return {"status":"RESEARCH_ONLY","samples":n,"calibration_n":len(cal),"test_n":len(test),
            "holdout_start":split,"nominal":.8,"stats":stats,
            "method":"causal EWMA Q/R; 20-return volatility-scaled absolute log residuals"}
