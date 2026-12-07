"""Bound canonical live ingestion to a verified broker clock and recent closed bars."""

FRAME_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "H1": 3600, "H4": 14400}


def verified_live_bars(bars, offset, clock, now):
    if (clock["reason"] != "verified" or clock["sample_offset"] != offset
            or clock["sample_count"] < 2 or clock["sample_at"] is None
            or not 0 <= (now - clock["sample_at"]).total_seconds() <= 45):
        return False
    for bar in bars:
        step = FRAME_SECONDS[bar["timeframe"]]
        age = now.timestamp() - bar["time"]
        if (bar["symbol"] != "XAUUSD_l" or bar["time"] % 60 != 0
                or not step - 30 <= age <= 2 * step + 120):
            return False
    return True
