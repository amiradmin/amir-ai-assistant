from assistant.replay_risk import atr_exit

def test_long_target():
    assert atr_exit(100, 1, 2, [(100, 104, 99, 103)]) == (103, "target", 0)

def test_short_target():
    assert atr_exit(100, -1, 2, [(100, 101, 96, 97)]) == (97, "target", 0)

def test_ambiguous_prefers_stop():
    assert atr_exit(100, 1, 2, [(100, 104, 97, 101)]) == (98, "ambiguous_stop", 0)

def test_stop_gap():
    assert atr_exit(100, 1, 2, [(100, 101, 99, 100), (95, 96, 94, 95)]) == (95, "stop", 1)

def test_time_exit():
    assert atr_exit(100, 1, 2, [(100, 101, 99, 100.5)]) == (100.5, "time", 0)

def test_invalid_bar():
    assert atr_exit(100, 1, 2, [(100, 99, 98, 100)]) is None
