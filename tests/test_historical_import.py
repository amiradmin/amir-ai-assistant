from assistant.historical_import import read_row
import pytest
def test_utc():
    r=dict(time="2026-12-04 21:30:00+00:00",open=10,high=12,low=9,close=11,tick_volume=10,spread=3)
    assert read_row(r,"M15")[2].utcoffset().total_seconds()==0
    r["time"]="2026-12-04 23:30:00+02:00"
    with pytest.raises(ValueError):read_row(r,"M15")
