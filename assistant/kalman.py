"""Causal local-linear Kalman trend estimates for closed candles."""
from math import isfinite, sqrt


def estimate_trend(bars, interval_seconds, *, process_variance=1e-8,
                   measurement_variance=1e-6, warmup=20, scheduled_gap=None, adaptive_noise=False):
    """Return one estimate per bar; timestamps are UTC epoch seconds.

    Variances are in log-price units. Reset on gaps; reject unordered bars.
    Only pass verified closed bars. No future observations are used.
    """
    from math import log, exp
    if (not isfinite(interval_seconds) or interval_seconds <= 0
            or not isfinite(process_variance) or process_variance <= 0
            or not isfinite(measurement_variance) or measurement_variance <= 0
            or warmup < 2):
        raise ValueError("Invalid Kalman configuration")
    q, r = process_variance, measurement_variance
    previous = None
    result = []
    for bar in bars:
        t, close = float(bar["time"]), float(bar["close"])
        if not isfinite(t) or not isfinite(close) or close <= 0:
            raise ValueError("Invalid candle")
        if previous is not None and t <= previous:
            raise ValueError("Candles must be strictly chronological")
        z = log(close)
        bridged = previous is not None and t-previous!=interval_seconds and scheduled_gap is not None and scheduled_gap(previous,t,interval_seconds)
        if previous is None or (t - previous != interval_seconds and not bridged):
            q, r = process_variance, measurement_variance
            fast_var, slow_var = None, None
            level, slope = z, 0.0
            a, b, d = r, 0.0, r
            count = 1
            innovation = 0.0
        else:
            if adaptive_noise and fast_var is not None:
                ratio = max(.25, min(4.0, fast_var/max(slow_var, 1e-12)))
                q = process_variance * ratio**2
                r = measurement_variance * ratio
            if bridged:
                # Preserve observed-bar state, inflate uncertainty at reopening.
                a += r * 4
                d += r
            level += slope
            # F P F' + Q, with integrated white acceleration noise.
            ap, bp, dp = a + 2*b + d + q/3, b + d + q/2, d + q
            innovation = z - level
            s = ap + r
            k0, k1 = ap/s, bp/s
            level += k0 * innovation
            slope += k1 * innovation
            a, b, d = ap*r/s, bp*r/s, max(0.0, dp - bp*bp/s)
            count += 1
            if adaptive_noise and not bridged:
                change2 = (z - previous_z)**2
                fast_var = change2 if fast_var is None else .15*change2+.85*fast_var
                slow_var = change2 if slow_var is None else .02*change2+.98*slow_var
        previous = t
        previous_z = z
        slope_std = sqrt(d)
        score = slope / slope_std if slope_std else 0.0
        ready = count >= warmup
        result.append({
            "time": t, "close": close,
            "process_variance": q, "measurement_variance": r, "filtered_price": exp(level),
            "slope_bps_per_bar": slope * 10000,
            "slope_std_bps": slope_std * 10000,
            "level_variance": a, "level_slope_covariance": b, "slope_variance": d,
            "trend_score": score, "innovation_bps": innovation * 10000,
            "bars_since_reset": count, "ready": ready,
            "trend": ("UP" if score > 1 else "DOWN" if score < -1 else "FLAT")
                     if ready else "WARMUP",
        })
    return result
