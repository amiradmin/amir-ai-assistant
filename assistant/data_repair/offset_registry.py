"""Reviewed broker-wall offset periods. Unlisted times have no approved conversion."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
VERSION = "litefinance-xauusd-2026-12-05.v1"
BROKER = "LiteFinance-MT5-Live"
SYMBOL = "XAUUSD_l"


@dataclass(frozen=True)
class OffsetPeriod:
    start: datetime
    end: datetime
    minutes: int | None
    status: str
    evidence: str

    def covers_utc(self, start, end):
        offset = timedelta(minutes=self.minutes)
        return self.start <= start + offset < end + offset <= self.end


def wall(value):
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


PERIODS = (
    OffsetPeriod(wall("2026-03-08"), wall("2026-03-31"), None, "unverified",
                 "Native archive changes its first and last wall-clock bars around the spring transition."),
    OffsetPeriod(wall("2026-07-01"), wall("2026-08-01"), None, "unverified",
                 "Summer native archive sample has no independent UTC anchor."),
    OffsetPeriod(wall("2026-10-25"), wall("2026-11-03"), None, "unverified",
                 "Native archive shows an autumn session shift. Exact offset boundaries are unverified."),
    OffsetPeriod(wall("2026-11-06T20:00"), wall("2026-12-05"), 120, "verified_sample_window",
                 "Previous native probe UTC+2 comparisons and the retained December 5 worker snapshot. "
                 "Bounded to the sampled winter span; no DST extrapolation."),
)


def for_wall_span(start, end):
    return next((period for period in PERIODS
                 if period.status == "verified_sample_window" and period.start <= start < end <= period.end), None)


def for_utc_span(start, end):
    return next((period for period in PERIODS
                 if period.status == "verified_sample_window" and period.covers_utc(start, end)), None)


def status():
    return {"version": VERSION, "unknown_outside_registry": True, "periods": [
        {"start": p.start.isoformat(), "end": p.end.isoformat(), "offset_minutes": p.minutes,
         "status": p.status, "evidence": p.evidence} for p in PERIODS
    ]}
