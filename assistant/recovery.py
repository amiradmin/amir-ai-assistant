"""Planning and validation for dry-run native MT5 history recovery."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path

from assistant.data_repair.offset_registry import BROKER, PERIODS, SYMBOL, UTC, OffsetPeriod
from assistant.data_repair.session_calendar import M1
from assistant.data_repair.utc_normalizer import MINUTES
from assistant.data_repair.validator import PRICE, matches, valid_ohlc

PAGE_BARS = 180
BOOTSTRAP = timedelta(hours=72)
HEARTBEAT = timedelta(seconds=45)
SETTLE = timedelta(seconds=5)
NATIVE_SOURCE = "mt5_copyrates_recovery"


@dataclass(frozen=True)
class Page:
    timeframe: str
    start: datetime
    end: datetime
    period: OffsetPeriod

    @property
    def step(self):
        return timedelta(minutes=MINUTES[self.timeframe])

    @property
    def offset(self):
        return timedelta(minutes=self.period.minutes)

    @property
    def wire(self):
        return self.timeframe, int((self.start + self.offset).timestamp()), int((self.end + self.offset).timestamp()), self.period.minutes


def utc_end(period):
    return period.end - timedelta(minutes=period.minutes)


def utc_start(period):
    return period.start - timedelta(minutes=period.minutes)


def floor_grid(moment, timeframe, period):
    step = MINUTES[timeframe] * 60
    offset = period.minutes * 60
    raw = int(moment.timestamp()) + offset
    return datetime.fromtimestamp(raw - raw % step - offset, UTC)


def ceil_grid(moment, timeframe, period):
    floor = floor_grid(moment, timeframe, period)
    return floor if floor == moment else floor + timedelta(minutes=MINUTES[timeframe])


def offset_at(periods, moment):
    return next((period for period in periods if utc_start(period) <= moment < utc_end(period)), None)


@lru_cache(maxsize=4)
def _load_periods(path, signature):
    document = json.loads(path.read_text())
    if document["version"] != 1 or document["broker"] != BROKER or document["symbol"] != SYMBOL:
        raise ValueError("Invalid reviewed recovery offset manifest")
    result = []
    for row in document["periods"]:
        if row["status"] != "verified":
            continue
        start, end = [datetime.fromisoformat(row[k]) for k in ("start_wall", "end_wall")]
        offset = row["offset_minutes"]
        evidence = row["evidence"]
        if (start.tzinfo is not None or end.tzinfo is not None or start >= end or
                any(t.second or t.microsecond for t in (start, end)) or
                type(offset) is not int or offset not in (120, 180) or not evidence.strip()):
            raise ValueError("Invalid verified recovery offset period")
        result.append(OffsetPeriod(start.replace(tzinfo=UTC), end.replace(tzinfo=UTC), offset, "verified", evidence))
    return tuple(result)


def reviewed_periods(filename=None):
    existing = tuple(p for p in PERIODS if p.status == "verified_sample_window")
    additional = ()
    if filename:
        path = Path(filename)
        info = path.stat()
        additional = _load_periods(path, (info.st_ino, info.st_size, info.st_mtime_ns))
    periods = tuple(sorted((*existing, *additional), key=utc_start))
    if any(utc_end(a) > utc_start(b) or a.end > b.start for a, b in zip(periods, periods[1:])):
        raise ValueError("Overlapping or ambiguous reviewed recovery offsets")
    return periods


def target_open(now, timeframe, periods):
    settled = now - SETTLE
    period = offset_at(periods, settled)
    return floor_grid(settled, timeframe, period) if period else None


def bootstrap(now, timeframe, periods, anchor=None):
    if anchor is not None:
        return anchor + timedelta(minutes=MINUTES[timeframe])
    earliest = now - BOOTSTRAP
    for period in periods:
        start = ceil_grid(max(earliest, utc_start(period)), timeframe, period)
        if start < min(now, utc_end(period)):
            return start
    return None


def next_page(timeframe, start, now, periods):
    if start is None or (period := offset_at(periods, start)) is None:
        return None
    if floor_grid(start, timeframe, period) != start:
        return None
    step = timedelta(minutes=MINUTES[timeframe])
    end = floor_grid(min(now - SETTLE, utc_end(period)), timeframe, period)
    return Page(timeframe, start, min(end, start + PAGE_BARS * step), period) if end > start else None


def normalize_page(page, bars):
    """Validate all submitted originals before any stage operation."""
    result = {}
    first = int((page.start + page.offset).timestamp())
    width = int(page.step.total_seconds())
    for bar in bars:
        raw = bar["server_time"]
        utc = datetime.fromtimestamp(raw, UTC) - page.offset
        prices = tuple(bar[k] for k in PRICE)
        if (not page.start <= utc < page.end or (raw - first) % width or utc in result or
                not valid_ohlc(prices) or bar["timeframe"] != page.timeframe):
            raise ValueError("Invalid native candle, grid, page range or duplicate timestamp")
        result[utc] = prices, bar["tick_volume"], bar["spread"]
    return result


def coverage_with_ranges(page, observed, calendar, witnessed=(), conflicts=()):
    """Absence proves neither scheduled closure nor data loss."""
    active, unknown, closures = 0, 0, 0
    ranges = []
    witnessed, conflicts = set(witnessed), set(conflicts)
    stamp = page.start
    minutes = MINUTES[page.timeframe]
    while stamp < page.end:
        states = {calendar.state(stamp + i * M1) for i in range(minutes)}
        label = None
        if stamp in conflicts or (stamp in observed and states == {"closed"}):
            unknown += 1
            label = "conflicting_evidence"
        elif stamp not in observed:
            if "active" in states or stamp in witnessed:
                active += 1
                label = "missing_active_candle"
            elif states == {"closed"}:
                closures += 1
            else:
                unknown += 1
                label = "unknown_session_coverage"
        if label:
            end = (stamp + page.step).isoformat()
            if ranges and ranges[-1]["reason"] == label and ranges[-1]["end"] == stamp.isoformat():
                ranges[-1]["end"] = end
            else:
                ranges.append({"start": stamp.isoformat(), "end": end, "reason": label})
        stamp += page.step
    return active, unknown, closures, ranges


def page_coverage(page, observed, calendar, witnessed=(), conflicts=()):
    return coverage_with_ranges(page, observed, calendar, witnessed, conflicts)[:3]


def compare_original(first, second):
    return matches(first[0], second[0]) and first[1:] == second[1:]
