"""Coverage and OHLC reconstruction using actual minute bars only."""
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from .reference_archive import aggregate
from .session_calendar import Calendar, M1
from .utc_normalizer import grid_valid
from .validator import valid_ohlc

H4 = timedelta(hours=4)


@dataclass(frozen=True)
class Coverage:
    observed: int
    expected: int | None
    percentage: float | None
    wall_percentage: float
    slots: dict
    missing_intervals: list
    calendar_conflict: bool

    @property
    def complete(self):
        return self.expected is not None and self.observed == self.expected and not self.calendar_conflict


def coverage(start, minutes, observed, calendar=None, witnessed=()):
    calendar = calendar or Calendar()
    expected = [start + i * M1 for i in range(minutes)]
    observed = set(observed)
    witnessed = set(witnessed)
    slots = Counter()
    intervals = []
    for t in expected:
        state = calendar.state(t)
        if t in observed:
            slots["observed_closed" if state == "closed" else "observed"] += 1
            continue
        if t in witnessed:
            state = "calendar_conflict" if state == "closed" else "active"
        slots[state] += 1
        if intervals and intervals[-1]["end"] == t.isoformat() and intervals[-1]["state"] == state:
            intervals[-1]["end"] = (t + M1).isoformat()
        else:
            intervals.append({"start": t.isoformat(), "end": (t + M1).isoformat(), "state": state})
    count = len(observed.intersection(expected))
    unknown = sum(slots[key] for key in ("unknown_offset", "unknown_session", "possible_closure", "calendar_conflict"))
    conflict = bool(slots["observed_closed"] or slots["calendar_conflict"])
    total = minutes - slots["closed"] if not unknown and not conflict else None
    percent = round(100 * count / total, 2) if total else None
    return Coverage(count, total, percent, round(100 * count / minutes, 2), dict(slots), intervals, conflict)


def rebuild_h4(start, rows, calendar=None):
    if not grid_valid(start, "H4", "broker") or not rows:
        return None, False
    times = [time for time, _ in rows]
    if times != sorted(set(times)) or any(not start <= t < start + H4 or (t - start) % M1 for t in times):
        return None, False
    if any(not valid_ohlc(prices) for _, prices in rows):
        return None, False
    return aggregate([prices for _, prices in rows]), coverage(start, 240, times, calendar).complete
