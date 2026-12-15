"""V26 causal minute-origin forecasts for fixed broker M5/M15 close targets."""
from math import exp,isfinite
from assistant.kalman import estimate_trend
VERSION="v26-r1"
WINDOW=180
MIN_BARS=60
FRAMES={"M5":300,"M15":900}
MODELS=("ROLLING_KALMAN","ROLLING_ADAPTIVE","LAST_PRICE")
def tail(bars,origin):
    result=[]
    for b in bars:
        if b["time"]+60>origin:continue
        if b.get("source")!="ea_utc" or not isfinite(b["close"]) or b["close"]<=0:
            result=[];continue
        if result and b["time"]-result[-1]["time"]!=60:result=[]
        result.append(b)
    return result[-WINDOW:]
def targets(origin,step):
    # First target is the close of the current/next aligned timeframe candle.
    first=(origin//step+1)*step
    return [first+i*step for i in range(5)]
def predict(history,origin,step):
    if len(history)<MIN_BARS or history[-1]["time"]+60!=origin:raise ValueError("Missing current verified M1 history")
    if step not in FRAMES.values():raise ValueError("Invalid frame")
    ref=history[-1]["close"]
    estimates=[estimate_trend(history,60,adaptive_noise=a)[-1] for a in (False,True)]
    result=[]
    for i,t in enumerate(targets(origin,step),1):
        minutes=(t-origin)/60
        # Damped log-price slope: fixed experimental recipe, not trained ML.
        effective=sum(.9**j for j in range(int(minutes)))
        p={k:ref*exp(z["slope_bps_per_bar"]/10000*effective) for k,z in zip(MODELS[:2],estimates)}
        p["LAST_PRICE"]=ref
        if not all(isfinite(v) and v>0 for v in p.values()):raise ValueError("Invalid forecast")
        result.append(dict(horizon=i,target=t,predictions=p))
    return result
