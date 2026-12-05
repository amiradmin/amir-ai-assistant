import numpy as np
import pandas as pd
from assistant.market_intelligence import session_segments, indicators_v3

def test_candidate_gap_and_unexpected_gap():
    t = pd.to_datetime(["2025-01-06 21:30","2025-01-06 21:45","2025-01-06 23:00","2025-01-06 23:30"], utc=True)
    segments, candidate = session_segments(pd.DataFrame({"time":t}))
    assert candidate.tolist() == [False,False,True,False]
    assert segments.tolist() == [1,1,1,2]

def test_hurst_and_causal_prefix():
    a = pd.date_range("2025-01-06 00:00", "2025-01-06 21:45",freq="15min",tz="UTC")
    b = pd.date_range("2025-01-06 23:00",periods=90,freq="15min",tz="UTC")
    t = a.append(b)
    c = 2000 + np.random.default_rng(42).normal(size=len(t)).cumsum()
    d = pd.DataFrame(dict(time=t,close=c,high=c+1,low=c-1,tick_volume=100))
    full = indicators_v3(d)
    assert np.isfinite(full.hurst_128.iloc[140])
    prefix = indicators_v3(d.iloc[:150])
    pd.testing.assert_series_equal(full.hurst_128.iloc[:150],prefix.hurst_128)
