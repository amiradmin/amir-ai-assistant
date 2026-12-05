"""Experimental causal indicators; no trading decisions or future labels."""
import numpy as np
import pandas as pd

def hurst(values):
    x = np.asarray(values, dtype=float)
    lags = np.arange(2, 21)
    if len(x) < 100 or not np.isfinite(x).all():
        return np.nan
    s = np.array([np.std(x[k:] - x[:-k]) for k in lags])
    if (s <= 0).any():
        return np.nan
    return float(np.polyfit(np.log(lags), np.log(s), 1)[0])

def indicators(candles, *, segment_ids=None):
    d = candles.copy().reset_index(drop=True)
    t = pd.to_datetime(d.time, utc=True)
    # Reset on gaps, including market closures. Never bridge missing bars.
    segments = t.diff().ne(pd.Timedelta("15min")).cumsum() if segment_ids is None else np.asarray(segment_ids)
    parts = []
    for _, g in d.groupby(segments, sort=False):
        g = g.copy()
        c = g.close.astype(float)
        ribbon = pd.concat([c.ewm(span=n, adjust=False, min_periods=50).mean()
                            for n in (10,20,30,40,50)], axis=1)
        ribbon.columns = [10,20,30,40,50]
        ranks = ribbon.rank(axis=1)
        g["spearman"] = ranks.apply(lambda r: r.corr(pd.Series([5,4,3,2,1], index=r.index)), axis=1)
        tr = pd.concat([g.high-g.low,(g.high-c.shift()).abs(),(g.low-c.shift()).abs()],axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        g["ribbon_width_atr"] = (ribbon.max(axis=1)-ribbon.min(axis=1))/atr.replace(0,np.nan)
        for n in (128,256,512):
            g[f"hurst_{n}"] = c.rolling(n).apply(hurst,raw=True)
        g["hurst_change"] = g.hurst_128.diff(4)
        g["momentum_4"] = c.pct_change(4, fill_method=None)
        for n in (10,50):
            g[f"ema_slope_{n}"] = ribbon[n].pct_change(4, fill_method=None)
        r = c.pct_change(fill_method=None)
        g["autocorrelation_1"] = r.rolling(64).corr(r.shift(1))
        v = g.get("tick_volume",g.get("volume"))
        if v is not None:
            v = pd.to_numeric(v,errors="coerce")
            g["relative_tick_volume"] = v/v.shift().rolling(20).mean().replace(0,np.nan)
        parts.append(g)
    return pd.concat(parts,ignore_index=True) if parts else d

def session_segments(candles):
    """Experimental observed-bar clock: bridge only candidate daily maintenance gaps.
    Not a verified broker calendar. Weekend and other gaps reset history.
    UTC gap starts at 20:45 or 21:45, resumes 22:00 or 23:00
    respectively (one-hour closure plus one bar interval).
    """
    t = pd.to_datetime(candles.time, utc=True).reset_index(drop=True)
    prev = t.shift()
    delta = t.diff()
    candidate = (delta.eq(pd.Timedelta("75min")) &
                 prev.dt.hour.isin([20,21]) & prev.dt.minute.eq(45) &
                 prev.dt.dayofweek.isin([0,1,2,3]) &
                 t.dt.minute.eq(0))
    return (delta.ne(pd.Timedelta("15min")) & ~candidate).cumsum(), candidate

def indicators_v3(candles):
    segments, _ = session_segments(candles)
    return indicators(candles, segment_ids=segments)
