import numpy as np
import pandas as pd
import pytest

from assistant.data import load_candles
from assistant.features import make_examples
from assistant.splits import chronological_split


def candles(n=700):
    times = pd.date_range("2026-01-01", periods=n, freq="15min", tz="UTC")
    close = 2000 + np.arange(n) * .03 + np.sin(np.arange(n) / 4) * 2
    return pd.DataFrame({"time": times, "open": close-.2, "high": close+.6,
                         "low": close-.6, "close": close})


def test_valid_data_and_label_splits(tmp_path):
    p = tmp_path / "ok.csv"
    candles().to_csv(p, index=False)
    frame = load_candles(p)
    examples = make_examples(frame, neutral_return=.0001)
    train, val, test = chronological_split(examples)
    assert len(examples) > 400
    assert train["time"].max() < val["time"].min() < test["time"].min()
    assert set(examples["target"]).issubset({0, 1, 2})


def test_reject_invalid_ohlc(tmp_path):
    p = tmp_path / "bad.csv"
    f = candles()
    f.loc[5, "high"] = f.loc[5, "low"] - 1
    f.to_csv(p, index=False)
    with pytest.raises(ValueError, match="High"):
        load_candles(p)


def test_missing_candle_rejected_for_features():
    f = candles()
    # Remove bar 300; neither trailing features nor forward labels may
    # span that gap. The earliest later valid example is after 20 new bars.
    missing = f.loc[300, "time"]
    f = pd.concat([f.iloc[:300], f.iloc[301:]], ignore_index=True)
    examples = make_examples(f)
    invalid_start = missing - pd.Timedelta(minutes=4 * 15)
    invalid_end = missing + pd.Timedelta(minutes=20 * 15)
    assert not examples["time"].between(invalid_start, invalid_end).any()


def test_last_horizon_bars_have_no_labels():
    f = candles()
    examples = make_examples(f)
    assert examples["time"].max() <= f["time"].iloc[-5]
