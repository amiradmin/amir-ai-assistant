import numpy as np
import pandas as pd
from assistant.market_intelligence import indicators, hurst

def test_constant_hurst():
    assert np.isnan(hurst(np.ones(128)))

def test_causal_prefix():
    c=2000+np.random.default_rng(42).normal(size=160).cumsum()
    d=pd.DataFrame(dict(time=pd.date_range("2026-01-01",periods=len(c),freq="15min",tz="UTC"),close=c,high=c+1,low=c-1))
    pd.testing.assert_frame_equal(indicators(d).iloc[:140],indicators(d.iloc[:140]))
