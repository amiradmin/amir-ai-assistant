"""Independent implementation of the notebook's first-barrier research idea."""
import numpy as np

WINDOW = 100
HORIZON = 30
BARRIER = 2.0
CLASSES = ("NEUTRAL", "UP", "DOWN")

def normalize(prices):
    x = np.asarray(prices, dtype=np.float32)
    if x.shape != (WINDOW, 4) or not np.isfinite(x).all():
        raise ValueError("Invalid feature window")
    scale = x.std()
    if scale <= 0:
        raise ValueError("Constant feature window")
    return (x - x.mean()) / scale

def label(entry, future):
    for o, h, l, c in future:
        up, down = h >= entry + BARRIER, l <= entry - BARRIER
        if up and down:
            return None  # OHLC cannot resolve first touch.
        if up:
            return 1
        if down:
            return 2
    return 0

def valid_prices(p):
    p = np.asarray(p)
    return (np.isfinite(p).all() and (p > 0).all()
            and (p[:, 1] >= p.max(axis=1)).all()
            and (p[:, 2] <= p.min(axis=1)).all())

def samples(times, prices):
    """Call separately per chronological partition: no cross-boundary labels."""
    times = np.asarray(times)
    prices = np.asarray(prices)
    if not valid_prices(prices):
        raise ValueError("Invalid OHLC")
    gaps = np.r_[0, np.cumsum(np.diff(times) != 60)]
    xs, ys = [], []
    for i in range(WINDOW, len(times) - HORIZON + 1):
        if gaps[i-WINDOW] != gaps[i+HORIZON-1]:
            continue
        y = label(prices[i-1, 3], prices[i:i+HORIZON])
        if y is None:
            continue
        try:
            x = normalize(prices[i-WINDOW:i])
        except ValueError:
            continue
        xs.append(x)
        ys.append(y)
    return np.asarray(xs, dtype=np.float32), np.asarray(ys, dtype=np.int64)
