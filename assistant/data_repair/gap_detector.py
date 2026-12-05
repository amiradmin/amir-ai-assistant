"""Count grid opens strictly between observed candle opens."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

from .offset_registry import PERIODS, UTC, for_utc_span
from .session_calendar import Calendar, M1

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Gap:
    start: datetime
    end: datetime
    missing: int
    classification: str
    slots: dict
    irregular_spacing: bool


def detect_gap(previous, following, minutes, calendar=None):
    step = minutes * M1
    start = EPOCH + ((previous - EPOCH) // step + 1) * step
    if start >= following:
        return None
    missing = (following - start - timedelta(microseconds=1)) // step + 1
    irregular = any((t - EPOCH) % step for t in (previous, following))
    calendar = calendar or Calendar()
    slots = Counter()
    if not calendar.records and not for_utc_span(start, following):
        # Runs outside the operational window need no per-minute expansion.
        overlaps = any(p.minutes is not None and
                       start < p.end - timedelta(minutes=p.minutes) and
                       following > p.start - timedelta(minutes=p.minutes) for p in PERIODS)
        if not overlaps:
            slots["unknown_offset"] = missing
    if not slots:
        for i in range(missing):
            bar_start = start + i * step
            states = {calendar.state(bar_start + j * M1) for j in range(minutes)}
            if "active" in states:
                slots["missing_active"] += 1
            elif states == {"closed"}:
                slots["scheduled_closure"] += 1
            elif "unknown_offset" in states:
                slots["unknown_offset"] += 1
            elif states <= {"closed", "possible_closure"}:
                slots["possible_closure"] += 1
            else:
                slots["unknown_session"] += 1
    names = {"missing_active": "missing_active_session", "scheduled_closure": "scheduled_closure",
             "unknown_offset": "unknown_historical_offset", "possible_closure": "possible_scheduled_closure",
             "unknown_session": "unknown_historical_session"}
    classification = names[next(iter(slots))] if len(slots) == 1 else "mixed_session_status"
    return Gap(start, following, missing, classification, dict(slots), irregular)
