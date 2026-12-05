"""Aggregate actual M1 rows in a broker-aligned H4 interval."""
from datetime import timedelta

from .utc_normalizer import WINTER_OFFSET, known_broker_offset
from .validator import valid_ohlc

H4 = timedelta(hours=4)
M1 = timedelta(minutes=1)


def rebuild_h4(start, rows):
    wall = start + WINTER_OFFSET
    if wall.hour % 4 or wall.minute or wall.second or wall.microsecond:
        return None, False
    if not known_broker_offset(start, start + H4):
        return None, False
    if not rows or any(not valid_ohlc(prices) for _, prices in rows):
        return None, False
    expected = [start + i * M1 for i in range(240)]
    times = [time for time, _ in rows]
    if times != sorted(set(times)) or any(not start <= time < start + H4 for time in times):
        return None, False
    prices = (rows[0][1][0], max(p[1] for _, p in rows), min(p[2] for _, p in rows), rows[-1][1][3])
    return prices, times == expected
