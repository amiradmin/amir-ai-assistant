"""Price agreement and timestamp coverage are independent checks."""
from datetime import timedelta
from math import isfinite

PRICE = ("open", "high", "low", "close")
PRICE_TOLERANCE = 0.011  # Existing probe comparison tolerance.
STALE_AFTER = timedelta(minutes=5)


def valid_ohlc(prices):
    o, h, l, c = prices
    return all(isfinite(p) and p > 0 for p in prices) and l <= min(o, c) <= max(o, c) <= h


def matches(first, second):
    return all(abs(a - b) <= PRICE_TOLERANCE for a, b in zip(first, second, strict=True))


def stale(received_at, now):
    return not 0 <= (now - received_at).total_seconds() <= STALE_AFTER.total_seconds()
