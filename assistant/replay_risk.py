"""Pure OHLC replay helpers. Prices are illustrative bid-like bars, not fills."""
from math import isfinite


def atr_exit(entry, direction, atr, bars, stop_atr=1.0, reward=1.5):
    """Return exit price, reason and bar index; stop wins ambiguous candles."""
    if direction not in (-1, 1) or not all(isfinite(x) and x > 0 for x in (entry, atr, stop_atr, reward)) or not bars:
        return None
    stop = entry - direction * atr * stop_atr
    target = entry + direction * atr * stop_atr * reward
    if min(stop, target) <= 0:
        return None
    for i, bar in enumerate(bars):
        if len(bar) != 4 or not all(isfinite(x) and x > 0 for x in bar):
            return None
        o, h, l, c = bar
        if not l <= min(o,c) <= max(o,c) <= h:
            return None
        if direction * (o-stop) <= 0:
            return o, "stop", i
        if direction * (o-target) >= 0:
            return target, "target", i
        stop_hit = l <= stop if direction == 1 else h >= stop
        target_hit = h >= target if direction == 1 else l <= target
        if stop_hit:
            return stop, "ambiguous_stop" if target_hit else "stop", i
        if target_hit:
            return target, "target", i
    return bars[-1][3], "time", len(bars)-1
