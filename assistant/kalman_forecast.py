"""Research-only forward projections from immutable M15 snapshot candles."""
from math import exp, log, sqrt, isfinite
from assistant.kalman import estimate_trend
from assistant.forecast_models import HORIZONS, STEP

Q, R = 1e-8, 1e-6
Z80 = 1.2815515655446004


def forecast_kalman(context, cutoff):
    recent = context.get("recent", {}).get("M15", {})
    if recent.get("status") != "AVAILABLE" or recent.get("as_of") != cutoff or context.get("origin") != cutoff:
        return {}
    rows = recent.get("candles", [])
    reference = context.get("reference_close")
    if len(rows) < 20 or not isinstance(reference, (int, float)) or not isfinite(reference) or reference <= 0:
        return {}
    try:
        bars = [{"time": row[0], "close": row[4]} for row in rows]
        if bars[-1]["time"] + STEP != cutoff or abs(bars[-1]["close"] - reference) > 1e-5:
            return {}
        state = estimate_trend(bars, STEP, process_variance=Q, measurement_variance=R)[-1]
        if not state["ready"]:
            return {}
        result = {}
        for frame, horizon in HORIZONS.items():
            n = horizon // STEP
            mean = log(state["filtered_price"]) + n * state["slope_bps_per_bar"] / 10000
            variance = (state["level_variance"] + 2*n*state["level_slope_covariance"]
                        + n*n*state["slope_variance"] + Q*n**3/3 + R)
            width = Z80 * sqrt(max(0, variance))
            low, mid, high = exp(mean-width), exp(mean), exp(mean+width)
            if all(isfinite(x) for x in (low, mid, high)) and 0 < low <= mid <= high:
                result[frame] = {"low": low, "predicted_close": mid, "high": high,
                    "filter_samples": state["bars_since_reset"], "inference_device": "CPU",
                    "cutoff": cutoff, "interval_level": 80,
                    "interval_method": "kalman_log_price_gaussian_uncalibrated",
                    "process_variance": Q, "measurement_variance": R}
        return result
    except (ValueError, ArithmeticError, TypeError, IndexError, KeyError):
        return {}
