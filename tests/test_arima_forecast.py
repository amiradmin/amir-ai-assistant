from assistant.arima_forecast import contiguous_closes, forecast_arima

def bars(n):
    return [(i*900,100,101,99,100,10) for i in range(n)]

def test_latest_contiguous_only():
    rows=bars(100)
    assert len(contiguous_closes(rows,90000,100))==100
    assert len(contiguous_closes(rows[:20]+rows[21:],90000,100))==79
    assert not contiguous_closes(rows,90900,100)
    assert not contiguous_closes(rows,90000,101)

def test_minimum_history():
    assert forecast_arima([100]*63,90000)=={}

def test_actual_arima_fit():
    import pytest
    pytest.importorskip("statsmodels")
    import random
    rng=random.Random(42)
    closes=[3700.]
    for _ in range(255):
        closes.append(closes[-1]+rng.gauss(0,2))
    result=forecast_arima(closes,256*900)
    assert set(result)=={"M15","H1","H4"}
    for forecast in result.values():
        assert 0<forecast["low"]<=forecast["predicted_close"]<=forecast["high"]
        assert forecast["training_device"]=="CPU"
