from datetime import datetime, timedelta

import pytest

from assistant.data_repair.offset_registry import UTC
from assistant.data_repair.session_calendar import Calendar
from assistant.recovery import (
    PAGE_BARS, bootstrap, next_page, normalize_page, page_coverage, reviewed_periods, target_open,
)

START = datetime(2026, 11, 20, 6, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
PERIODS = reviewed_periods()


def native_bar(page, stamp, **changes):
    return {"timeframe": page.timeframe, "server_time": int((stamp + page.offset).timestamp()),
            "open": 2000, "high": 2002, "low": 1999, "close": 2001,
            "tick_volume": 10, "spread": 2, **changes}


@pytest.mark.parametrize("minutes", [90, 180, 1440, 4320])
def test_outage_paginated_end_exclusive(minutes):
    now = START + minutes * MINUTE + timedelta(seconds=5)
    cursor = START
    counts = []
    end = target_open(now, "M1", PERIODS)
    while page := next_page("M1", cursor, now, PERIODS):
        assert page.start == cursor
        assert page.end <= end
        count = (page.end - page.start) // MINUTE
        counts.append(count)
        assert count <= PAGE_BARS
        cursor = page.end
    assert cursor == end and sum(counts) == minutes
    assert len(counts) == (minutes + PAGE_BARS - 1) // PAGE_BARS


def test_recovery_refuses_empty_active_and_unknown_even_on_weekend():
    start = datetime(2026, 11, 21, 12, tzinfo=UTC)
    end = start + 90 * MINUTE
    page = next_page("M1", start, end + timedelta(seconds=5), PERIODS)
    assert page_coverage(page, {}, Calendar()) == (0, 90, 0)
    assert page_coverage(page, {}, Calendar(((start, end, "closed"),))) == (0, 0, 90)
    assert page_coverage(page, {}, Calendar(((start, end, "active"),))) == (90, 0, 0)
    assert page_coverage(page, {start: ()}, Calendar(((start, end, "closed"),))) == (0, 1, 89)


def test_native_ohlc_grid_duplicates_and_end_validation():
    page = next_page("H4", START, START + timedelta(hours=12, seconds=5), PERIODS)
    first = native_bar(page, page.start)
    assert list(normalize_page(page, [first])) == [page.start]
    for bars in ([first, first], [native_bar(page, page.end)], [native_bar(page, page.start + MINUTE)],
                 [native_bar(page, page.start, high=1998)], [dict(first, timeframe="H1")]):
        with pytest.raises(ValueError):
            normalize_page(page, bars)


def test_unreviewed_offsets_stop_at_boundary_and_bootstrap_is_bounded():
    end = datetime(2026, 12, 4, 22, tzinfo=UTC)
    assert next_page("M1", end, end + 90 * MINUTE, PERIODS) is None
    assert target_open(end + 90 * MINUTE, "H4", PERIODS) is None
    assert bootstrap(START, "M1", PERIODS) == START - timedelta(hours=72)
    assert bootstrap(START, "M1", PERIODS, START - timedelta(days=10)) == START - timedelta(days=10) + MINUTE


def test_only_independently_reviewed_periods_extend_recovery(tmp_path):
    import json
    from assistant.data_repair.offset_registry import BROKER, SYMBOL

    file = tmp_path / "offsets.json"
    period = {"start_wall": "2026-12-05", "end_wall": "2026-12-08", "offset_minutes": 120,
              "status": "candidate", "evidence": "separate UTC sample fixture"}
    data = {"version": 1, "broker": BROKER, "symbol": SYMBOL, "periods": [period]}
    file.write_text(json.dumps(data))
    assert reviewed_periods(file) == PERIODS
    period["status"] = "verified"
    file.write_text(json.dumps(data))
    assert target_open(datetime(2026, 12, 6, 6, tzinfo=UTC), "M1", reviewed_periods(file))
    period["start_wall"] = "2026-12-04"
    file.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Overlapping"):
        reviewed_periods(file)
