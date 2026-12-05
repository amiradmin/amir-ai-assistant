"""Normalize only timestamps inside the existing winter correction window."""
from datetime import datetime, timedelta, timezone

SYMBOL = "XAUUSD_l"
BROKER = "LiteFinance-MT5-Live"
WINTER_OFFSET = timedelta(minutes=120)
# These are broker wall times encoded as Unix seconds, as in historical_import.
WINTER_START = datetime(2026, 10, 29, tzinfo=timezone.utc)
WINTER_END = datetime(2026, 12, 6, tzinfo=timezone.utc)
MINUTES = {"M1": 1, "M5": 5, "M15": 15, "H1": 60, "H4": 240}


def known_broker_offset(start, end):
    return WINTER_START <= start + WINTER_OFFSET < end + WINTER_OFFSET <= WINTER_END


def normalize(server_time, offset_minutes, timeframe):
    if offset_minutes != 120 or not WINTER_START.timestamp() <= server_time < WINTER_END.timestamp():
        raise ValueError("unverified_offset")
    if server_time % (MINUTES[timeframe] * 60):
        raise ValueError("misaligned_timestamp")
    return datetime.fromtimestamp(server_time, timezone.utc) - WINTER_OFFSET
