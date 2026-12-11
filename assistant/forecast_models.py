"""Experimental walk-forward regression and ensemble helpers (no order execution)."""
from math import isfinite, sqrt
from statistics import median

STEP = 900
HORIZONS = {"M15": 900, "H1": 3600, "H4": 14400}
MODELS = ("ridge", "lightgbm", "xgboost", "lstm", "gru")
AI = ("gemini", "groq", "cloudflare")
MIN_TRAIN = 300
MIN_WEIGHT = 30


def features(bars):
    """Only past closes/volumes; returns in percent, no future-derived scaling."""
    if len(bars) < 32:
        return None
    tail = bars[-32:]
    if any(b[0]-a[0] != STEP for a,b in zip(tail,tail[1:])):
        return None
    if any(not all(isfinite(v) for v in b[1:]) or not 0 < b[3] <= b[4] <= b[2] for b in tail):
        return None
    closes = [b[4] for b in tail]
    ref = closes[-1]
    returns = [100*(b/a-1) for a,b in zip(closes,closes[1:])]
    mean = sum(returns)/len(returns)
    volatility = sqrt(sum((r-mean)**2 for r in returns)/len(returns))
    typical = median(b[5] for b in tail[:-1])
    return [*(100*(ref/closes[-1-n]-1) for n in (1,3,5,10,20,30)),
            volatility, 100*(max(b[2] for b in tail)/ref-1),
            100*(min(b[3] for b in tail)/ref-1),
            100*sum((b[2]-b[3])/b[4] for b in tail[-14:])/14,
            tail[-1][5]/typical if typical>0 else 0,
            ((tail[-1][0]+STEP)//3600)%24]


def training_examples(bars, horizon, cutoff, feature_fn=features):
    """Non-overlapping, contiguous label windows that have ended by cutoff."""
    x, y, ends = [], [], []
    count = horizon//STEP
    next_origin = 0
    for i in range(31,len(bars)-count):
        origin = bars[i][0]+STEP
        end = origin+horizon
        if end>cutoff or origin<next_origin:
            continue
        if any(b[0]-a[0]!=STEP for a,b in zip(bars[i:i+count],bars[i+1:i+count+1])):
            continue
        f = feature_fn(bars[i-31:i+1])
        actual = bars[i+count][4]
        if f is None or not isfinite(actual) or actual<=0:
            continue
        x.append(f)
        y.append(100*(actual/bars[i][4]-1))
        ends.append(end)
        next_origin=end
    return x,y,ends


def make_model(name):
    if name=="ridge":
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        from sklearn.linear_model import Ridge
        return make_pipeline(StandardScaler(),Ridge(alpha=10))
    if name=="lightgbm":
        from lightgbm import LGBMRegressor
        return LGBMRegressor(n_estimators=120,num_leaves=15,max_depth=4,min_child_samples=30,
                             learning_rate=.035,random_state=42,n_jobs=1,verbosity=-1)
    if name=="xgboost":
        from xgboost import XGBRegressor
        return XGBRegressor(n_estimators=120,max_depth=3,learning_rate=.035,subsample=.85,
                            colsample_bytree=.85,random_state=42,n_jobs=1,verbosity=0)
    raise ValueError("Unknown model")


def fit_predict(name,x,y,current,reference):
    """Chronological calibration residuals; interval is empirical, not guaranteed coverage."""
    if len(x)<MIN_TRAIN:
        return None
    split=int(len(x)*.8)
    model=make_model(name)
    model.fit(x[:split],y[:split])
    validation=model.predict(x[split:])
    residuals=sorted(float(a-b) for a,b in zip(y[split:],validation))
    if not residuals or not all(isfinite(v) for v in residuals):
        return None
    change=float(model.predict([current])[0])
    lo,hi=residuals[int(.1*(len(residuals)-1))],residuals[int(.9*(len(residuals)-1))]
    prices=[reference*(1+r/100) for r in (change+min(lo,0),change,change+max(hi,0))]
    if not all(isfinite(v) and v>0 for v in prices):
        return None
    return {"low":prices[0],"predicted_close":prices[1],"high":prices[2],
            "validation_mae_pct":sum(abs(v) for v in residuals)/len(residuals),
            "train_samples":split,"calibration_samples":len(residuals)}


def ensemble_weights(errors, providers):
    """Shared prior completed windows only; conservative shrinkage to equal weight."""
    n=len(providers)
    if not n:
        return {}
    if len(errors)<MIN_WEIGHT:
        return {p:1/n for p in providers}
    mae={p:sum(row[p] for row in errors)/len(errors) for p in providers}
    raw={p:1/max(mae[p],.01) for p in providers}
    total=sum(raw.values())
    return {p:.5/n+.5*raw[p]/total for p in providers}
