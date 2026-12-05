import numpy as np
import pandas as pd
from assistant.deep_brain import features, COLS, predict

def frame():
    t=pd.date_range("2026-01-01",periods=200,freq="15min",tz="UTC")
    return pd.DataFrame({"time":t,"close":2000+np.sin(np.arange(200)/5)+np.arange(200)*.1})

def test_causal_prefix():
    d=frame()
    a=features(d.iloc[:150])
    b=features(d)
    pd.testing.assert_frame_equal(a,b.loc[a.index])
    assert len(COLS)==21

def test_gap_resets():
    d=frame().drop(index=150)
    assert features(d).time.max()<d.time.iloc[150]

def test_no_model(tmp_path):
    assert predict([],tmp_path)["reason"]=="MODEL_NOT_TRAINED"
