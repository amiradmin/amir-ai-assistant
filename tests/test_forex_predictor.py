import importlib.util
from pathlib import Path
import numpy as np

spec = importlib.util.spec_from_file_location("forex_core",Path(__file__).resolve().parents[1]/"forex_predictor"/"core.py")
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)

def test_barrier_order_and_ambiguity():
    assert core.label(100, [[100,102,99,101]]) == 1
    assert core.label(100, [[100,101,98,99]]) == 2
    assert core.label(100, [[100,102,98,100]]) is None
    assert core.label(100, [[100,101,99,100]]) == 0

def test_gap_and_partition():
    p = np.tile([100.,101.,99.,100.],(130,1))
    t = np.arange(130)*60
    x,y = core.samples(t,p)
    assert x.shape == (1,100,4) and y.tolist()==[0]
    t[70:] += 60
    assert len(core.samples(t,p)[1]) == 0
    assert len(core.samples(t[:100],p[:100])[1]) == 0
