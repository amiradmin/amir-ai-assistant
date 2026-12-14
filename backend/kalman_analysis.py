"""Research-only Kalman annotation for the existing market response."""
import time

from assistant.kalman import estimate_trend

INTERVALS = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600, "H4": 14400}
# Historical CSV is explicitly research-only; unknown provenance is excluded.
SOURCES = {"ea_utc", "historical_csv"}


def annotate_bars(bars, timeframe, *, now=None, scheduled_gap=None):
    interval = INTERVALS[timeframe]
    now = time.time() if now is None else now
    result = [dict(bar, kalman=None) for bar in bars]
    segment = []

    def flush():
        if not segment:
            return
        try:
            estimates = estimate_trend([result[i] for i in segment], interval, scheduled_gap=scheduled_gap)
        except (ValueError, ArithmeticError):
            return
        for i, estimate in zip(segment, estimates):
            result[i]["kalman"] = estimate

    for i, bar in enumerate(result):
        if (bar.get("source") not in SOURCES
                or bar["time"] + interval > now):
            flush()
            segment = []
            continue
        if segment and result[segment[-1]]["source"] != bar["source"]:
            flush()
            segment = []
        segment.append(i)
    flush()
    return result
