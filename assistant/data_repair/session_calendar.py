"""Current weekly hours give candidates. Only reviewed history proves closures."""
from datetime import datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path

from .offset_registry import UTC, for_utc_span

M1 = timedelta(minutes=1)


class Calendar:
    def __init__(self, records=()):
        self.records = tuple(records)

    def state(self, minute):
        for start, end, state in self.records:
            if start <= minute < end:
                return state
        period = for_utc_span(minute, minute + M1)
        if period is None:
            return "unknown_offset"
        wall = minute + timedelta(minutes=period.minutes)
        wall_minute = wall.hour * 60 + wall.minute
        weekday = wall.weekday()
        opens = 66 if weekday == 0 else 62
        if weekday >= 5 or not opens <= wall_minute < 1439:
            return "possible_closure"
        return "unknown_session"


@lru_cache(maxsize=1)
def _load(path, signature):
    manifest = json.loads(path.read_text())
    if manifest["version"] != 1 or manifest["broker"] != "LiteFinance-MT5-Live" or manifest["symbol"] != "XAUUSD_l":
        raise ValueError("Unsupported session evidence manifest")
    records = []
    for row in manifest["intervals"]:
        if row["status"] != "verified":
            continue
        start, end = (datetime.fromisoformat(row[key]) for key in ("start_utc", "end_utc"))
        if any(t.utcoffset() != timedelta() or t.second or t.microsecond for t in (start, end)):
            raise ValueError("Session evidence requires UTC minute boundaries")
        if not start < end or row["state"] not in ("active", "closed") or not row["evidence"].strip():
            raise ValueError("Invalid verified session interval")
        records.append((start.astimezone(UTC), end.astimezone(UTC), row["state"]))
    records.sort()
    if any(left[1] > right[0] for left, right in zip(records, records[1:])):
        raise ValueError("Overlapping historical session intervals")
    return Calendar(records)


def load_calendar(filename):
    if not filename:
        return Calendar()
    path = Path(filename)
    info = path.stat()
    return _load(path, (info.st_ino, info.st_size, info.st_mtime_ns))
