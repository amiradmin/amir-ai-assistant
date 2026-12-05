"""Keep native broker grids and legacy UTC grids separate."""
from datetime import datetime, timedelta, timezone

from .offset_registry import BROKER, SYMBOL, for_utc_span, for_wall_span

MINUTES = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240}


def known_broker_offset(start, end):
    return for_utc_span(start, end) is not None


def normalize(server_time, offset_minutes, timeframe):
    step = timedelta(minutes=MINUTES[timeframe])
    try:
        start = datetime.fromtimestamp(server_time, timezone.utc)
        period = for_wall_span(start, start + step)
    except (OverflowError, OSError, ValueError):
        period = None
    if period is None or offset_minutes != period.minutes:
        raise ValueError("unverified_offset")
    if server_time % int(step.total_seconds()):
        raise ValueError("misaligned_timestamp")
    return start - timedelta(minutes=period.minutes)


def grid_valid(start, timeframe, grid):
    step = timedelta(minutes=MINUTES[timeframe])
    if grid == "broker":
        period = for_utc_span(start, start + step)
        if period is None:
            return None
        start += timedelta(minutes=period.minutes)
    return (start - datetime(1970, 1, 1, tzinfo=timezone.utc)) % step == timedelta()
