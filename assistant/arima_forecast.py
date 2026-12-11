"""CPU ARIMA on contiguous closed M15 log prices, one fit for all horizons."""
from math import isfinite, log, exp
from datetime import datetime, timezone
from assistant.forecast_models import STEP, HORIZONS

MIN_BARS = 64
MAX_BARS = 256
ORDER = (1, 1, 1)


def contiguous_closes(rows, cutoff, reference):
    if not rows or rows[-1][0] + STEP != cutoff:
        return []
    if not isfinite(reference) or reference <= 0 or abs(rows[-1][4]-reference)>0.00001:
        return []
    closes=[]
    expected=cutoff-STEP
    for row in reversed(rows[-MAX_BARS:]):
        if row[0]!=expected or not isfinite(row[4]) or row[4]<=0:
            break
        closes.append(float(row[4]))
        expected-=STEP
    return list(reversed(closes))


def forecast_arima(closes, cutoff):
    if len(closes)<MIN_BARS:
        return {}
    from statsmodels.tsa.arima.model import ARIMA
    model=ARIMA([log(c) for c in closes],order=ORDER,trend="n")
    fit=model.fit(method_kwargs={"maxiter":75})
    if not fit.mle_retvals.get("converged",False):
        raise ValueError("ARIMA fit did not converge")
    result=fit.get_forecast(steps=max(HORIZONS.values())//STEP)
    means=result.predicted_mean
    intervals=result.conf_int(alpha=.2)
    stamp=datetime.now(timezone.utc).isoformat()
    output={}
    for frame,horizon in HORIZONS.items():
        i=horizon//STEP-1
        try:
            lo,mid,hi=exp(float(intervals[i][0])),exp(float(means[i])),exp(float(intervals[i][1]))
        except (OverflowError,ValueError):
            continue
        if all(isfinite(v) for v in (lo,mid,hi)) and 0<lo<=mid<=hi:
            output[frame]={"low":lo,"predicted_close":mid,"high":hi,
                           "order":list(ORDER),"train_samples":len(closes),"training_device":"CPU",
                           "inference_device":"CPU","trained_at":stamp,"cutoff":cutoff,
                           "interval_level":80,"interval_method":"arima_log_price_model"}
    return output
