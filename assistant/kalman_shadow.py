"""Persisted ridge challenger; numeric coefficients only, no pickle or live promotion."""
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from assistant.kalman import estimate_trend
from assistant.kalman_learning import examples, extract_features, feature_profile

def features(history,step,scheduled_gap=None,adaptive=False,short_m15=False):
    return extract_features(history,step,scheduled_gap,adaptive,short_m15)

INTERVAL_VERSION = 2

def volatility_scale(x,step):
    # The longest existing volatility feature (bps) is computed from past closes.
    # Same feature vector and window at training and issuance.
    return np.maximum(1e-6,np.asarray(x)[..., -1]/10000)

def interval_bounds(model,history,step,prices,scheduled_gap=None):
    u=model.get("uncertainty") or {}
    multipliers=np.asarray(u.get("volatility_multiplier",[]),dtype=float)
    if multipliers.shape!=(5,) or not np.isfinite(multipliers).all():
        return [(None,None)]*5
    x=features(history,step,scheduled_gap,adaptive=model.get("version") in ("ridge-adaptive-v4","ridge-m15-v5"),short_m15=model.get("version")=="ridge-m15-v5")
    if x is None:
        return [(None,None)]*5
    radius=multipliers*volatility_scale(x,step)
    return [(float(p*np.exp(-q)),float(p*np.exp(q))) if np.isfinite(q) and 0<=q<10 else (None,None) for p,q in zip(prices,radius)]

def model_version(step):
    return 'ridge-m15-v5' if step==900 else 'ridge-adaptive-v4'

def train(bars,step,scheduled_gap=None):
    data=list(examples(bars,step,scheduled_gap,adaptive=True,short_m15=True))
    if len(data)<500:
        return None
    origin=np.array([r[0] for r in data])
    target=np.array([r[1] for r in data])
    x=np.array([r[2] for r in data])
    ref=np.array([r[3] for r in data])
    actual=np.array([r[4] for r in data])
    y=10000*np.log(actual/ref[:,None])
    c1,c2=origin[int(len(data)*.6)],origin[int(len(data)*.8)]
    initial=(origin<c1)&(target<=c1)
    validation=(origin>=c1)&(target<=c2)&(origin<c2)
    fit=(origin<c2)&(target<=c2)
    test=origin>=c2
    if min(initial.sum(),validation.sum(),test.sum())<50:
        return None
    def fitted(mask,half_life):
        weights=np.ones(int(mask.sum())) if not half_life else np.exp2(-(target[mask].max()-target[mask])/(half_life*86400))
        return make_pipeline(StandardScaler(),Ridge(alpha=1000)).fit(x[mask],y[mask],ridge__sample_weight=weights,standardscaler__sample_weight=weights)
    def prices(model,mask):
        return ref[mask,None]*np.exp(np.clip(model.predict(x[mask]),-1000,1000)/10000)
    candidates=[]
    for days in (0,30,90):
        p=prices(fitted(initial,days),validation)
        candidates.append((float(np.mean(np.abs(p-actual[validation]))),days))
    _,days=min(candidates)
    # Separate chronological calibration and test: the calibration model is
    # fitted only before the calibration boundary, not on its residuals.
    ccal=origin[int(len(data)*.65)]
    ctest=origin[int(len(data)*.82)]
    interval_fit=(origin<ccal)&(target<=ccal)
    calibration=(origin>=ccal)&(origin<ctest)&(target<=ctest)
    interval_test=origin>=ctest
    # Fixed uniform weighting for interval experiment avoids tuning on calibration.
    uncertainty=None
    if min(interval_fit.sum(),calibration.sum(),interval_test.sum())>=50:
        interval_model=fitted(interval_fit,0)
        cal_prediction=prices(interval_model,calibration)
        errors=np.abs(np.log(actual[calibration]/cal_prediction))
        rank=min(len(errors)-1,int(np.ceil((len(errors)+1)*.8))-1)
        radius=np.sort(errors,axis=0)[rank]
        test_prediction=prices(interval_model,interval_test)
        coverage=np.mean(np.abs(np.log(actual[interval_test]/test_prediction))<=radius,axis=0)
        scale=volatility_scale(x,step)
        normalized=errors/scale[calibration,None]
        multiplier=np.sort(normalized,axis=0)[rank]
        scaled_radius=scale[interval_test,None]*multiplier
        test_errors=np.abs(np.log(actual[interval_test]/test_prediction))
        uncertainty={"nominal":0.8,"method":"historical absolute log error; exploratory transfer to refitted model",
                     "radius":radius.tolist(),"volatility_multiplier":multiplier.tolist(),
                     "volatility_window":feature_profile(step,True)[2][-1],
                     "volatility_holdout_coverage":np.mean(test_errors<=scaled_radius,axis=0).tolist(),
                     "static_mean_width":np.mean(test_prediction*(np.exp(radius)-np.exp(-radius)),axis=0).tolist(),
                     "volatility_mean_width":np.mean(test_prediction*(np.exp(scaled_radius)-np.exp(-scaled_radius)),axis=0).tolist(),"calibration_n":int(calibration.sum()),"test_n":int(interval_test.sum()),
                     "holdout_coverage":coverage.tolist(),"holdout_start":int(ctest)}
    prediction=prices(fitted(fit,days),test)
    truth=actual[test]
    reference=ref[test,None]
    original=reference*np.exp(x[test,3,None]/10000)*(1+x[test,0,None]*np.arange(1,6)/10000)
    historical=[]
    for h in range(5):
        a=truth[:,h]; r=reference[:,0]; p=prediction[:,h]; o=original[:,h]
        historical.append({"horizon":h+1,"n":int(test.sum()),
            "ridge_accuracy":float(100*np.mean(np.sign(p-r)==np.sign(a-r))),
            "original_accuracy":float(100*np.mean(np.sign(o-r)==np.sign(a-r))),
            "ridge_mae":float(np.mean(np.abs(p-a))),"original_mae":float(np.mean(np.abs(o-a))),
            "baseline_mae":float(np.mean(np.abs(r-a)))})
    model=fitted(np.ones(len(data),dtype=bool),days)
    scaler,ridge=model.steps[0][1],model.steps[1][1]
    return {"version":model_version(step),"samples":len(data),"target_end":int(target.max()),
            "mean":scaler.mean_.tolist(),"scale":scaler.scale_.tolist(),
            "coef":ridge.coef_.tolist(),"intercept":ridge.intercept_.tolist(),"alpha":1000,
            "feature_minimum":feature_profile(step,True)[0],"warmup":feature_profile(step,True)[1],"feature_windows":list(feature_profile(step,True)[2]),"half_life_days":days,"historical":historical,"holdout_start":int(c2),
            "interval_version":INTERVAL_VERSION,"uncertainty":uncertainty,"historical_note":"Retrospective holdout before full-data refit; not live performance"}

def predict(model,history,step,scheduled_gap=None):
    x=features(history,step,scheduled_gap,adaptive=model.get('version') in ('ridge-adaptive-v4','ridge-m15-v5'),short_m15=model.get('version')=='ridge-m15-v5')
    if x is None:
        return None
    y=np.asarray(model["coef"])@((x-model["mean"])/model["scale"])+model["intercept"]
    prices=history[-1]["close"]*np.exp(np.clip(y,-1000,1000)/10000)
    return prices.tolist() if np.isfinite(prices).all() and (prices>0).all() else None
