from assistant.kalman import estimate_trend
from backend.kalman_analysis import annotate_bars


def bars(n=40, source="ea_utc"):
    return [{"time": 60 * (i+1), "close": 2000 + i*2, "source": source}
            for i in range(n)]


def test_causal_prefix():
    data = bars()
    assert estimate_trend(data, 60)[:25] == estimate_trend(data[:25], 60)


def test_warmup_and_gap_reset():
    data = bars()
    data[25:] = [dict(b, time=b["time"]+60) for b in data[25:]]
    values = estimate_trend(data, 60)
    assert not values[18]["ready"]
    assert values[19]["ready"]
    assert values[25]["bars_since_reset"] == 1
    assert not values[25]["ready"]


def test_unverified_and_unclosed_excluded():
    data = bars()
    data[20]["source"] = "legacy_unverified"
    values = annotate_bars(data, "M1", now=data[-1]["time"])
    assert values[19]["kalman"]["ready"]
    assert values[20]["kalman"] is None
    assert values[21]["kalman"]["bars_since_reset"] == 1
    assert values[-1]["kalman"] is None


def test_source_change_resets():
    data = bars()
    data[20:] = [dict(b, source="historical_csv") for b in data[20:]]
    values = annotate_bars(data, "M1", now=10000)
    assert values[20]["kalman"]["bars_since_reset"] == 1
    assert values[-1]["kalman"]["ready"]


def test_flat_prices():
    data = [dict(b, close=2000) for b in bars()]
    assert estimate_trend(data, 60)[-1]["trend"] == "FLAT"
