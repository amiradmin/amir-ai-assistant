"""Persisted ridge challenger; numeric coefficients only, no pickle or live promotion."""
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman import estimate_trend
from assistant.kalman_learning import examples

def features(history,step):
    if len(history)<40:
        return None
    history=history[-180:]
    k=estimate_trend(history,step)[-1]
    prices=np.array([v["close"] for v in history])
    ref=prices[-1]
    returns=np.diff(np.log(prices))
    x=[k["slope_bps_per_bar"],k["trend_score"],k["innovation_bps"],10000*np.log(k["filtered_price"]/ref)]
    for w in (5,10,20,30):
        x.extend([10000*np.log(ref/prices[-w-1]),10000*np.std(returns[-w:])])
    return np.array(x)

def train(bars,step):
    data=list(examples(bars,step))
    if len(data)<500:
        return None
    x=np.array([r[2] for r in data])
    ref=np.array([r[3] for r in data])
    y=10000*np.log(np.array([r[4] for r in data])/ref[:,None])
    # Fixed strong regularization from prior research; fit all resolved historical labels.
    model=make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x,y)
    scaler,ridge=model.steps[0][1],model.steps[1][1]
    return {"version":"ridge-v1","samples":len(data),"target_end":int(data[-1][1]),
            "mean":scaler.mean_.tolist(),"scale":scaler.scale_.tolist(),
            "coef":ridge.coef_.tolist(),"intercept":ridge.intercept_.tolist(),"alpha":1000}

def predict(model,history,step):
    x=features(history,step)
    if x is None:
        return None
    y=np.asarray(model["coef"])@((x-model["mean"])/model["scale"])+model["intercept"]
    prices=history[-1]["close"]*np.exp(np.clip(y,-1000,1000)/10000)
    return prices.tolist() if np.isfinite(prices).all() and (prices>0).all() else None
