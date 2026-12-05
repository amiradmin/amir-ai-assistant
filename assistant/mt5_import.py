"""Native MT5 M1 import, explicit timezone and complete-bar aggregation."""
from pathlib import Path
import numpy as np
import pandas as pd

def read_m1(path, timezone):
    if not timezone:
        raise ValueError("Confirm source timezone first")
    d = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig")
    d.columns = [str(c).strip().strip("<>").lower() for c in d.columns]
    d = d.rename(columns={"tickvol":"tick_volume","vol":"real_volume"})
    if "date" in d:
        t = pd.to_datetime(d.pop("date").astype(str)+" "+d["time"].astype(str), format="%Y.%m.%d %H:%M:%S", errors="raise")
    else:
        t = pd.to_datetime(d["time"], errors="raise")
    if t.dt.tz is None:
        t = t.dt.tz_localize(timezone, ambiguous="raise", nonexistent="raise")
    d["time"] = t.dt.tz_convert("UTC")
    if d.time.isna().any() or d.time.duplicated().any() or not d.time.is_monotonic_increasing:
        raise ValueError("Timestamps must be valid, unique and sorted")
    if not d.time.eq(d.time.dt.floor("min")).all():
        raise ValueError("Expected minute-aligned M1 timestamps")
    cols = ["open","high","low","close"]
    optional = [c for c in ("tick_volume","real_volume","spread") if c in d]
    for c in cols+optional:
        d[c] = pd.to_numeric(d[c], errors="raise")
    if not np.isfinite(d[cols+optional].to_numpy()).all() or (d[cols]<=0).any().any():
        raise ValueError("Invalid numeric data")
    if (d.high < d[["open","close","low"]].max(axis=1)).any() or (d.low > d[["open","close","high"]].min(axis=1)).any():
        raise ValueError("Invalid OHLC")
    if optional and ((d[optional]<0).any().any() or (d[optional]%1!=0).any().any()):
        raise ValueError("Invalid volume/spread")
    if len(d)<2 or not d.time.diff().eq(pd.Timedelta("1min")).any():
        raise ValueError("Source must contain M1 candles")
    return d[["time",*cols,*optional]]

def aggregate(d, minutes):
    if minutes not in (1,5,15,60,240):
        raise ValueError("Unsupported timeframe")
    if minutes==1:
        return d.copy()
    g = d.set_index("time").resample(f"{minutes}min", label="left", closed="left")
    rules = dict(open="first",high="max",low="min",close="last")
    for c in ("tick_volume","real_volume"):
        if c in d: rules[c]="sum"
    if "spread" in d: rules["spread"]="max"
    return g.agg(rules).loc[g.size().eq(minutes)].reset_index()

def save_datasets(d, folder="data/raw"):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    counts={}
    for name,n in (("M1",1),("M5",5),("M15",15),("H1",60),("H4",240)):
        a=aggregate(d,n)
        p=folder/f"XAUUSD_{name}.csv"
        tmp=p.with_suffix(".tmp")
        a.to_csv(tmp,index=False)
        tmp.replace(p)
        counts[name]=len(a)
    return counts
