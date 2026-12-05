"""V3.1 experimental session features; historical calendar not verified."""
import numpy as np
import pandas as pd
from .market_intelligence import indicators

def session_segments(candles):
    t = pd.to_datetime(candles.time, utc=True).reset_index(drop=True)
    prev = t.shift()
    delta = t.diff()
    bridge = (delta.eq(pd.Timedelta("105min")) &
              prev.dt.dayofweek.isin([0,1,2,3]) &
              prev.dt.minute.eq(30) & prev.dt.hour.isin([20,21]) &
              t.dt.minute.eq(15) & t.dt.hour.eq(prev.dt.hour+2))
    return (delta.ne(pd.Timedelta("15min")) & ~bridge).cumsum(), bridge

def short_hurst(values):
    """Log-lag slope of price increment standard deviations; noisy short-window proxy."""
    x = np.asarray(values, dtype=float)
    if len(x)<32 or not np.isfinite(x).all():
        return np.nan
    lags = np.arange(2, min(21, len(x)//4+1))
    s = np.array([np.std(x[k:]-x[:-k]) for k in lags])
    if (s<=0).any():
        return np.nan
    return float(np.polyfit(np.log(lags),np.log(s),1)[0])

def features(candles, policy):
    d = candles.reset_index(drop=True)
    strict = pd.to_datetime(d.time,utc=True).diff().ne(pd.Timedelta("15min")).cumsum()
    if policy == "strict":
        result = indicators(d,segment_ids=strict)
        for n in (32,64):
            result[f"hurst_{n}"] = d.close.groupby(strict).transform(lambda c: c.rolling(n).apply(short_hurst,raw=True))
    elif policy == "bridge":
        result = indicators(d,segment_ids=session_segments(d)[0])
    else:
        raise ValueError("Unknown policy")
    return result
