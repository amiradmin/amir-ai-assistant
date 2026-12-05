import numpy as np
import pandas as pd
from assistant.session_v31 import session_segments,features

def test_gap_policy():
    t=pd.to_datetime(["2025-01-06 21:30","2025-01-06 23:15","2025-01-06 23:45","2025-01-07 20:30","2025-01-07 22:15","2025-01-10 21:30","2025-01-12 23:15"],utc=True)
    s,b=session_segments(pd.DataFrame({"time":t}))
    assert b.tolist()==[False,True,False,False,True,False,False]
    assert s.tolist()==[1,1,2,3,3,4,5]

def test_feature_availability_and_prefix():
    t=pd.date_range("2025-01-06 00:00","2025-01-06 21:30",freq="15min",tz="UTC").append(pd.date_range("2025-01-06 23:15",periods=85,freq="15min",tz="UTC"))
    c=2000+np.random.default_rng(42).normal(size=len(t)).cumsum()
    d=pd.DataFrame(dict(time=t,close=c,high=c+1,low=c-1,tick_volume=100))
    for policy,cols in [("strict",["hurst_32","hurst_64"]),("bridge",["hurst_128"])]:
        f=features(d,policy)
        p=features(d.iloc[:150],policy)
        for col in cols:
            assert f[col].notna().any()
            pd.testing.assert_series_equal(f[col].iloc[:150],p[col])
    assert features(d,"strict").hurst_128.isna().all()
