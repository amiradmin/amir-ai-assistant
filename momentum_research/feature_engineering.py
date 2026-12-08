"""Causal feature construction for one contiguous M1 segment."""
import numpy as np
import pandas as pd

def build_segment(close: pd.Series) -> pd.DataFrame:
    close = close.astype("float64")
    if not np.isfinite(close.to_numpy()).all() or (close <= 0).any():
        raise ValueError("Invalid close")
    result = pd.DataFrame(index=close.index)
    for span in (2, 5, 10):
        result[f"ema_{span}"] = close.ewm(span=span, adjust=False).mean()
    result["baseline"] = close
    result["target"] = close.rolling(5, min_periods=5).mean().shift(-5)
    return result.iloc[49:max(49, len(close)-5)].copy()

def self_test():
    close = pd.Series(np.arange(1, 61, dtype=float))
    result = build_segment(close)
    assert len(result) == 6
    assert result.index[0] == 49 and result.index[-1] == 54
    assert result.iloc[0]["target"] == 53
    assert result.iloc[0]["baseline"] == 50
    changed = close.copy()
    changed.iloc[50:] += 1000
    other = build_segment(changed)
    np.testing.assert_allclose(result.iloc[0][["ema_2","ema_5","ema_10","baseline"]], other.iloc[0][["ema_2","ema_5","ema_10","baseline"]])
    assert other.iloc[0]["target"] != result.iloc[0]["target"]
    assert build_segment(close.iloc[:54]).empty
    assert len(build_segment(close.iloc[:55])) == 1
    print("Synthetic feature tests passed; no real data accessed; no model fitted.")

if __name__ == "__main__":
    self_test()
