from math import isclose
from assistant.kalman_forecast import forecast_kalman
from assistant.forecast_models import HORIZONS


def context(n=32, step=0):
    candles = [[900*(i+1), 2000, 2000, 2000, 2000+step*i, 1, 0] for i in range(n)]
    cutoff = candles[-1][0]+900
    return {"origin": cutoff, "reference_close": candles[-1][4],
            "recent": {"M15": {"status": "AVAILABLE", "as_of": cutoff, "candles": candles}}}


def test_flat_forecast_and_intervals():
    c = context()
    f = forecast_kalman(c, c["origin"])
    assert set(f) == set(HORIZONS)
    for row in f.values():
        assert isclose(row["predicted_close"], 2000)
        assert row["low"] < row["predicted_close"] < row["high"]
    assert f["H4"]["high"]-f["H4"]["low"] > f["M15"]["high"]-f["M15"]["low"]


def test_upward_forecast():
    c = context(step=2)
    f = forecast_kalman(c, c["origin"])
    assert f["H4"]["predicted_close"] > f["H1"]["predicted_close"] > f["M15"]["predicted_close"]


def test_reject_short_stale_and_mismatched_inputs():
    c = context(19)
    assert not forecast_kalman(c, c["origin"])
    c = context()
    assert not forecast_kalman(c, c["origin"]+900)
    c["reference_close"] += 1
    assert not forecast_kalman(c, c["origin"])


def test_reject_gap_and_future_candle():
    c = context()
    c["recent"]["M15"]["candles"].pop(20)
    assert not forecast_kalman(c, c["origin"])
    c = context()
    c["recent"]["M15"]["candles"][-1][0] += 900
    assert not forecast_kalman(c, c["origin"])
