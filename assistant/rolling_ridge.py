"""V26.3: causal rolling Ridge, ten distinct frame/horizon regressions."""
import numpy as np
from assistant.rolling_forecast import FRAMES
KEY="ROLLING_RIDGE"
RECIPE="v26-ridge-r1"
LOOKBACK=60
ALPHA=20.
MIN_TRAIN=500
MIN_TEST=100
def features(logs,step,origin,h):
    z=np.asarray(logs,dtype=float)
    if len(z)!=LOOKBACK or not np.isfinite(z).all():raise ValueError("invalid input")
    ret=np.diff(z)*10000
    # M1 returns and volatility at multiple scales, plus aligned candle phase.
    phase=(origin%step)/step
    remaining=((origin//step+1)*step+(h-1)*step-origin)/60
    return np.array([*(10000*(z[-1]-z[-1-k]) for k in (1,3,5,10,15,30,59)),
      *(np.std(ret[-k:]) for k in (5,15,30,59)),
      *(np.mean(ret[-k:]>0) for k in (5,15,30)),
      phase,remaining,10000*(z[-1]-z[-1-int(origin%step//60)])])
def fit(x,y):
    x=np.asarray(x);y=np.asarray(y)
    mean=x.mean(axis=0);scale=x.std(axis=0);scale=np.where(scale<1e-9,1.,scale)
    z=(x-mean)/scale;intercept=float(y.mean())
    coef=np.linalg.solve(z.T@z+ALPHA*np.eye(z.shape[1]),z.T@(y-intercept))
    return dict(mean=mean.tolist(),scale=scale.tolist(),coef=coef.tolist(),intercept=intercept)
def estimate(model,x):
    return float(model["intercept"]+((x-np.asarray(model["mean"]))/np.asarray(model["scale"]))@np.asarray(model["coef"]))
def train(bars,truth):
    # bars: ascending verified M1 opens and closes. truth keyed by frame and target close epoch.
    times=np.array([t for t,p in bars],dtype=np.int64)
    logs=np.log([p for t,p in bars])
    groups={}
    for frame,step in FRAMES.items():
      for h in range(1,6):
        samples=[]
        for i in range(LOOKBACK-1,len(bars)):
          start=i-LOOKBACK+1
          if times[i]-times[start]!=(LOOKBACK-1)*60:continue
          o=int(times[i])+60;t=(o//step+h)*step
          actual=truth.get((frame,t))
          if actual is None:continue
          # Require all intervening M1 bars, so no session/gap crossing.
          j=i+(t-o)//60
          if j>=len(bars) or times[j]-times[i]!=t-o:continue
          samples.append((o,t,features(logs[start:i+1],step,o,h),10000*(np.log(actual)-logs[i])))
        if len(samples)<MIN_TRAIN+MIN_TEST:raise ValueError("insufficient samples "+frame+"/"+str(h))
        split=samples[int(len(samples)*.8)][0]
        a=[v for v in samples if v[1]<split];b=[v for v in samples if v[0]>=split]
        if len(a)<MIN_TRAIN or len(b)<MIN_TEST:raise ValueError("insufficient purged split")
        model=fit([v[2] for v in a],[v[3] for v in a])
        y=np.array([v[3] for v in b]);p=np.array([estimate(model,v[2]) for v in b])
        diagnostic=dict(train_n=len(a),test_n=len(b),mae_bps=float(np.mean(abs(p-y))),
          baseline_mae_bps=float(np.mean(abs(y))),direction_accuracy=float(np.mean(np.sign(p)==np.sign(y))),split=split)
        groups[frame+"/"+str(h)]=dict(model=fit([v[2] for v in samples],[v[3] for v in samples]),diagnostic=diagnostic)
    return dict(recipe=RECIPE,groups=groups,data_end=int(times[-1])+60)
def forecast(payload,history,origin,frame,h):
    if payload["recipe"]!=RECIPE or payload["data_end"]>origin:raise ValueError("future artifact")
    x=features(np.log([b["close"] for b in history[-LOOKBACK:]]),FRAMES[frame],origin,h)
    bps=estimate(payload["groups"][frame+"/"+str(h)]["model"],x)
    # Bounded output protects against out-of-distribution feature extrapolation.
    return float(history[-1]["close"]*np.exp(np.clip(bps,-200,200)/10000))
