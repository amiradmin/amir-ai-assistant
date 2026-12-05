"""Current weekly hours give closure candidates, never historical proof."""
from datetime import timedelta

from .utc_normalizer import WINTER_OFFSET, known_broker_offset


def classify(start, end):
    if not known_broker_offset(start, end):
        return "unexplained_unknown_offset"
    start, end = start + WINTER_OFFSET, end + WINTER_OFFSET
    day = start.replace(hour=0, minute=0, second=0, microsecond=0)
    while day < end:
        weekday = day.weekday()
        if weekday < 5:
            opens = day + timedelta(hours=1, minutes=6 if weekday == 0 else 2)
            closes = day + timedelta(hours=23, minutes=59)
            if start < closes and end > opens:
                return "unexplained"
        day += timedelta(days=1)
    return "possible_scheduled_closure"
