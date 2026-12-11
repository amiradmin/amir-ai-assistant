"""Research-only direct forecasts; explicit origin and horizon, no execution."""
from datetime import datetime, timezone
from math import isfinite
from statistics import median

HORIZONS = {"M15": 900, "H1": 3600, "H4": 14400}
SOURCES = {"ea_utc", "ea_corrected_utc"}


def recent_features(bars, step, now):
    closed = [b for b in bars if b.get("source") in SOURCES and b["time"] + step <= now]
    if not closed or now - closed[-1]["time"] - step > step + 60:
        return {"status": "UNAVAILABLE"}
    tail = [closed[-1]]
    for b in reversed(closed[:-1]):
        if tail[-1]["time"] - b["time"] != step or len(tail) >= 32:
            break
        tail.append(b)
    tail.reverse()
    if len(tail) < 20:
        return {"status": "UNAVAILABLE"}
    if any(not all(isfinite(b[k]) for k in ("open", "high", "low", "close"))
           or not 0 < b["low"] <= min(b["open"], b["close"]) <= max(b["open"], b["close"]) <= b["high"] for b in tail):
        return {"status": "UNAVAILABLE"}
    volumes = [b.get("volume", 0) for b in tail]
    typical = median(volumes[:-1])
    return {"status": "AVAILABLE", "as_of": tail[-1]["time"] + step,
            "candles": [[b[k] for k in ("time", "open", "high", "low", "close", "volume", "spread")] for b in tail],
            "columns": ["utc_open", "open", "high", "low", "close", "tick_volume", "spread_points"],
            "return_5": tail[-1]["close"] / tail[-6]["close"] - 1,
            "return_15": tail[-1]["close"] / tail[-16]["close"] - 1,
            "recent_high": max(b["high"] for b in tail),
            "recent_low": min(b["low"] for b in tail),
            "tick_volume_ratio": volumes[-1] / typical if typical > 0 else None}


def validate_forecasts(values, evidence):
    """Invalid or unavailable estimates are withheld, not replaced by guesses."""
    context = evidence.get("forecast_context", {})
    origin = context.get("origin")
    reference = context.get("reference_close")
    if type(origin) is not int or type(reference) not in (int, float) or not isfinite(reference) or reference <= 0:
        return {}
    if not isinstance(values, dict):
        return {}
    result = {}
    for frame, horizon in HORIZONS.items():
        row = values.get(frame)
        tech = evidence.get("technical", {}).get(frame, {})
        if tech.get("status") != "AVAILABLE" or tech.get("stale", True):
            continue
        atr = tech.get("atr14")
        if not isinstance(row, dict) or type(atr) not in (int, float) or not isfinite(atr) or atr <= 0:
            continue
        numbers = [row.get(key) for key in ("low", "close", "high")]
        if any(type(v) not in (int, float) or not isfinite(v) or v <= 0 for v in numbers):
            continue
        low, close, high = numbers
        if not low <= close <= high or max(abs(v-reference) for v in numbers) > 10*atr:
            continue
        result[frame] = {"origin": origin, "target": origin+horizon, "reference_close": reference,
                         "predicted_close": close, "low": low, "high": high}
    return result
