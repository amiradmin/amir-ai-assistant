"""Find internal gaps between stored UTC candle opens."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from .session_calendar import classify


@dataclass(frozen=True)
class Gap:
    start: datetime
    end: datetime
    missing: int
    classification: str


def detect_gap(previous, following, minutes):
    step = timedelta(minutes=minutes)
    start = previous + step
    if start >= following:
        return None
    if (following - start) % step:
        return Gap(start, following, 0, "irregular_spacing")
    return Gap(start, following, (following - start) // step, classify(start, following))
