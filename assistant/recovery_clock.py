"""Broker tick timestamps are checked against the independently synchronized Linux UTC clock."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import ctypes
import math
import sys

from assistant.data_repair.session_calendar import M1

TICK_AGE = timedelta(seconds=12)
SAMPLE_GAP = timedelta(seconds=45)
REOPEN_GRACE = timedelta(minutes=3)


def synchronized():
    if sys.platform != "linux":
        return False
    # adjtimex with modes=0 reads the kernel clock discipline without privileges.
    # An aligned buffer larger than struct timex accommodates supported Linux ABIs.
    try:
        timex = (ctypes.c_long * 128)()
        result = ctypes.CDLL(None).adjtimex(ctypes.byref(timex))
    except (AttributeError, OSError):
        return False
    return 0 <= result <= 4  # TIME_ERROR (5) includes STA_UNSYNC.


def tick_offset(now, tick, utc_synchronized):
    if not utc_synchronized:
        return None, "utc_clock_unsynchronized"
    if not tick:
        return None, "waiting_for_fresh_broker_ticks"
    bid, ask = tick["bid"], tick["ask"]
    if not math.isfinite(bid) or not math.isfinite(ask) or not 0 < bid <= ask:
        return None, "invalid_broker_tick"
    for minutes in (120, 180):
        lag = now.timestamp() - (tick["server_msc"] / 1000 - 60 * minutes)
        if -1 <= lag <= TICK_AGE.total_seconds():
            return minutes, None
    return None, "broker_tick_stale_or_offset_unknown"


def next_sample(old, now, raw, minutes):
    """Require distinct, advancing broker ticks across independent UTC receipts."""
    if old and old["sample_offset"] == minutes:
        elapsed = now - old["sample_at"]
        if timedelta() <= elapsed <= SAMPLE_GAP:
            if raw <= old["sample_raw"] or elapsed < timedelta(seconds=2):
                return None
            raw_elapsed = timedelta(milliseconds=raw - old["sample_raw"])
            if abs(raw_elapsed - elapsed) <= TICK_AGE:
                return old["sample_count"] + 1
    return 1


@dataclass(frozen=True)
class Weekend:
    close: datetime
    reopen: datetime
    offset: int
    prior_end: datetime


def broker_weekend(period, last_m1, sessions):
    """Use a dated, corroborated Friday M1 candle and the observed broker schedule."""
    offset = timedelta(minutes=period.minutes)
    wall = last_m1 + offset
    if wall.weekday() != 4:
        return None
    dates = {row["day"] for row in sessions}
    if not dates <= {1, 2, 3, 4, 5}:
        return None
    friday = [s for s in sessions if s["day"] == 5]
    monday = [s for s in sessions if s["day"] == 1]
    if not friday or not monday:
        return None
    closing = max(s["to"] for s in friday)
    opening = min(s["from"] for s in monday)
    if not (0 < closing <= 86400 and 0 <= opening < 86400 and closing % 60 == opening % 60 == 0):
        return None
    midnight = wall.replace(hour=0, minute=0, second=0, microsecond=0)
    close = midnight + timedelta(seconds=closing) - offset
    if last_m1 + M1 != close:
        return None
    from assistant.recovery import utc_end
    return Weekend(close, midnight + timedelta(days=3, seconds=opening) - offset, period.minutes, utc_end(period))


def same_session_bridge(prior_end, current, minutes, sessions):
    """Bound a gap by same-offset observations inside one advertised broker session."""
    if not timedelta() < current - prior_end <= timedelta(hours=4):
        return False
    offset = timedelta(minutes=minutes)
    first, last = prior_end + offset, current + offset
    if first.date() != last.date():
        return False
    midnight = first.replace(hour=0, minute=0, second=0, microsecond=0)
    day = (first.weekday() + 1) % 7
    return any(s["day"] == day and s["from"] <= (first - midnight).total_seconds()
               and (last - midnight).total_seconds() < s["to"] for s in sessions)
