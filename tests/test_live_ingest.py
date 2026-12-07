from datetime import datetime, timedelta, timezone

from assistant.live_ingest import verified_live_bars


def test_recent_closed_candle_requires_matching_fresh_clock():
    now = datetime(2026, 12, 7, 9, 17, tzinfo=timezone.utc)
    bar = {"symbol": "XAUUSD_l", "timeframe": "M15",
           "time": int(datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc).timestamp())}
    clock = {"reason": "verified", "sample_offset": 120,
             "sample_count": 2, "sample_at": now - timedelta(seconds=10)}
    assert verified_live_bars([bar], 120, clock, now)
    assert not verified_live_bars([bar], 180, clock, now)
    assert not verified_live_bars([bar], None, clock, now)
    assert not verified_live_bars([bar], 120, {**clock, "sample_at": now - timedelta(seconds=46)}, now)
    assert not verified_live_bars([bar], 120, {**clock, "sample_count": 1}, now)
    assert not verified_live_bars([{**bar, "time": bar["time"] - 3600}], 120, clock, now)
    assert not verified_live_bars([{**bar, "time": bar["time"] + 900}], 120, clock, now)
    assert not verified_live_bars([{**bar, "symbol": "XAUUSD_o"}], 120, clock, now)
