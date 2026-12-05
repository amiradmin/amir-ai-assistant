from datetime import datetime, timedelta

import pytest

from assistant.data_repair.offset_registry import UTC
from assistant.recovery import reviewed_periods
from assistant.recovery_clock import broker_weekend, next_sample, same_session_bridge, tick_offset
from assistant.system_heartbeat import interruption

CLOSE = datetime(2026, 12, 4, 21, 59, tzinfo=UTC)
REOPEN = datetime(2026, 12, 6, 23, 6, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
SCHEDULE = [{"day": 1, "from": 3960, "to": 86340}, {"day": 5, "from": 3720, "to": 86340}]


def tick(now, minutes):
    return {"server_msc": int((now + minutes * MINUTE).timestamp() * 1000), "bid": 2000, "ask": 2001}


def test_friday_close_and_saturday_stale_quote_never_verify_offset():
    pause = broker_weekend(reviewed_periods()[0], CLOSE - MINUTE, SCHEDULE)
    assert (pause.close, pause.prior_end, pause.reopen) == (CLOSE, CLOSE + MINUTE, REOPEN)
    assert broker_weekend(reviewed_periods()[0], CLOSE - 2 * MINUTE, SCHEDULE) is None
    saturday = CLOSE + timedelta(hours=12)
    assert tick_offset(saturday, tick(CLOSE, 120), True)[0] is None


def test_reopening_needs_advancing_ticks_and_synchronized_utc():
    sample = tick(REOPEN, 120)
    assert tick_offset(REOPEN, sample, False) == (None, "utc_clock_unsynchronized")
    assert tick_offset(REOPEN, sample, True) == (120, None)
    old = {"sample_at": REOPEN, "sample_raw": sample["server_msc"], "sample_offset": 120, "sample_count": 1}
    later = REOPEN + timedelta(seconds=10)
    assert next_sample(old, later, sample["server_msc"], 120) is None
    assert next_sample(old, later, tick(later, 120)["server_msc"], 120) == 2
    assert tick_offset(later, tick(later, 180), True) == (180, None)
    assert next_sample(old, later, tick(later, 180)["server_msc"], 180) == 1


def test_multiple_90_minute_bridges_are_bounded_by_one_session():
    monday = REOPEN + timedelta(hours=6)
    for start in (monday, monday + timedelta(hours=7)):
        assert same_session_bridge(start, start + 90 * MINUTE, 120, SCHEDULE)
    assert not same_session_bridge(monday, monday + timedelta(hours=5), 120, SCHEDULE)
    assert not same_session_bridge(CLOSE, REOPEN, 120, SCHEDULE)


@pytest.mark.parametrize(("clean", "boot", "expected"), [
    (True, "new", "host_shutdown"), (False, "new", "host_unclean_restart"),
    (True, "old", "service_restart"), (False, "old", "service_or_docker_interruption"),
])
def test_downtime_records_clean_shutdown_or_last_heartbeat(clean, boot, expected):
    prior = {"boot_id": "old", "clean_shutdown_at": CLOSE if clean else None,
             "last_heartbeat": CLOSE - timedelta(seconds=8)}
    end, elapsed, reason = interruption(prior, CLOSE + timedelta(minutes=90), boot)
    assert reason == expected and elapsed == (5400 if clean else 5408)
    assert end == (CLOSE if clean else prior["last_heartbeat"])
