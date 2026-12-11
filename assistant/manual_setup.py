"""Deterministic, manual-only breakout and retest policy."""
from dataclasses import dataclass
from math import ceil, floor, isfinite
from statistics import mean

SYMBOL = "XAUUSD_l"
STEP = 900
STRATEGY = "M15 breakout and retest with H1 alignment"
VERIFIED_SOURCES = {"ea_utc", "ea_corrected_utc", "historical_csv"}
TERMINAL = {"ENTRY_MISSED", "SETUP_INVALIDATED", "SETUP_EXPIRED"}
ACTIONS = {
    "NO_SETUP": "Wait for a fresh Gemini report with aligned M15 and H1 scores.",
    "DATA_NOT_READY": "Do not trade. Check the market data issue below.",
    "WAIT_FOR_BREAKOUT": "Wait for an M15 candle to close beyond the breakout level.",
    "WAIT_FOR_RETEST": "Wait for a later M15 candle to retest the breakout level.",
    "WAIT_FOR_CONFIRMATION": "Wait for a later M15 candle to close in the setup direction beyond the retest close.",
    "ENTRY_CONFIRMED": "Review the entry zone, stop loss and targets before trading manually.",
    "ENTRY_MISSED": "Do not enter. The executable quote ran beyond the entry zone.",
    "SETUP_INVALIDATED": "Do not enter. Review the rejection reason and wait for a new setup.",
    "SETUP_EXPIRED": "Do not enter. Wait for a new setup.",
}


@dataclass(frozen=True)
class Policy:
    retest_atr: float = 0.20
    entry_atr: float = 0.30
    stop_atr: float = 0.15
    max_spread_atr: float = 0.15
    min_reward_risk: float = 1.5
    ttl: int = 5400
    extra_cost: float | None = None

    def __post_init__(self):
        positive = (self.retest_atr, self.entry_atr, self.stop_atr,
                    self.max_spread_atr, self.min_reward_risk, self.ttl)
        if not all(isfinite(value) and value > 0 for value in positive) or (
            self.extra_cost is not None and (not isfinite(self.extra_cost) or self.extra_cost < 0)
        ):
            raise ValueError("Invalid manual setup policy")


def valid_price(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def check_bars(bars, step, now, scheduled_gap):
    if len(bars) < 50:
        return "Need 50 verified closed candles"
    if not 0 <= now - bars[-1]["time"] - step < step + 60:
        return "Latest candle is stale or unclosed"
    if any(b["time"] % step for b in bars):
        return "Candle timestamps are off grid"
    for bar in bars:
        if bar.get("source") not in VERIFIED_SOURCES:
            return "Candle provenance is unverified"
        o, h, low, c = (bar[key] for key in ("open", "high", "low", "close"))
        if not all(map(valid_price, (o, h, low, c))) or not low <= min(o, c) <= max(o, c) <= h:
            return "Invalid OHLC data"
    if any(b["time"] - a["time"] != step and
           not scheduled_gap(a["time"], b["time"], step // 60) for a, b in zip(bars, bars[1:])):
        return "Unexpected candle gap"
    return None


def atr(bars):
    return mean(max(b["high"] - b["low"], abs(b["high"] - a["close"]),
                    abs(b["low"] - a["close"])) for a, b in zip(bars[-15:-1], bars[-14:]))


def new_setup(report, scores, bars, policy, now):
    sign = 1 if scores["M15"] > 0 else -1
    key, extreme = ("high", max) if sign == 1 else ("low", min)
    # Use the range that existed at analysis time. Freeze it before monitoring.
    level = extreme(b[key] for b in bars[-21:-1])
    return {
        "id": report, "strategy": STRATEGY, "symbol": SYMBOL,
        "direction": "BUY" if sign == 1 else "SELL", "scores": scores,
        "quality": min(abs(scores["M15"]), abs(scores["H1"])),
        "created_at": now, "expires_at": report + policy.ttl,
        "breakout": level, "atr": atr(bars), "cursor": bars[-1]["time"],
        "seed_candle": bars[-1]["time"],
        "status": "WAIT_FOR_BREAKOUT", "reason": None, "events": [],
    }


def transition(setup, status, now, reason=None, candle=None):
    setup.update(status=status, reason=reason)
    if not any(event["status"] == status for event in setup["events"]):
        setup["events"].append({"status": status, "at": now, "candle": candle, "reason": reason})


def structure(bars, key, peak):
    """Three closed neighbors on each side must already exist."""
    return [
        (index, b[key]) for index, b in enumerate(bars[3:-3], 3)
        if all((b[key] - neighbor[key]) * peak > 0
               for neighbor in (*bars[index - 3:index], *bars[index + 1:index + 4]))
    ]


def plan(setup, bars, hourly, quote, specification, policy):
    sign = 1 if setup["direction"] == "BUY" else -1
    tick = specification["tick_size"]
    spread = quote["ask"] - quote["bid"]
    entry = quote["ask"] if sign == 1 else quote["bid"]
    close = bars[-1]["close"]
    anchor = close + spread if sign == 1 else close
    max_distance = setup["atr"] * policy.entry_atr
    low, high = anchor - max_distance, anchor + max_distance
    if sign * (entry - anchor) > max_distance:
        return "ENTRY_MISSED", "Quote moved past the continuation candle", {}
    if not low <= entry <= high:
        return "SETUP_INVALIDATED", "Executable quote reversed outside the entry zone", {}

    stop_key, target_key = ("low", "high") if sign == 1 else ("high", "low")
    stop_swings = structure(bars[-35:], stop_key, -sign)
    if not stop_swings:
        return "SETUP_INVALIDATED", "No confirmed recent swing for a stop", {}
    retest = next(event["candle"] for event in setup["events"]
                  if event["status"] == "WAIT_FOR_CONFIRMATION")
    extreme = min if sign == 1 else max
    swing = extreme([stop_swings[-1][1], *(b[stop_key] for b in bars if b["time"] >= retest)])
    stop = swing - sign * setup["atr"] * policy.stop_atr + (spread if sign == -1 else 0)
    stop = (floor(stop / tick) if sign == 1 else ceil(stop / tick)) * tick
    worst = high if sign == 1 else low
    best = low if sign == 1 else high
    min_distance = specification["point"] * specification["stops_level"]
    if stop <= 0 or sign * (best - stop) <= min_distance + spread:
        return "SETUP_INVALIDATED", "Structural stop overlaps the entry zone or broker stop distance", {}

    levels = set()
    for series in (bars, hourly):
        # A pivot breached before confirmation cannot cap future reward.
        for pivot, level in structure(series, target_key, sign):
            if sign * (level - close) <= 0:
                continue
            if any(sign * (b["close"] - level) > 0 for b in series[pivot + 1:]):
                continue
            levels.add((floor(level / tick) if sign == 1 else ceil(level / tick)) * tick)
    targets = sorted(levels, reverse=sign == -1)
    if len(targets) < 2 or sign * (targets[0] - worst) <= min_distance + spread:
        return "SETUP_INVALIDATED", "Two usable structural targets are required", {}

    cost = policy.extra_cost + setup["atr"] * policy.max_spread_atr
    ratio = (sign * (targets[0] - worst) - cost) / (sign * (worst - stop) + cost)
    if ratio < policy.min_reward_risk:
        return "SETUP_INVALIDATED", "Nearest target fails the cost-adjusted reward/risk minimum", {}
    return "ENTRY_CONFIRMED", None, {
        "entry": entry, "zone": [low, high], "stop": stop, "tp1": targets[0],
        "tp2": targets[1], "reward_risk": ratio, "spread": spread, "cost": cost,
    }


def advance(setup, now, bars, hourly, quote, specification, policy, data_issue=None):
    status = setup["status"]
    if status in TERMINAL:
        return
    if now >= setup["expires_at"]:
        transition(setup, "SETUP_EXPIRED", now, "Analysis validity window ended")
        return
    if data_issue:
        return

    sign = 1 if setup["direction"] == "BUY" else -1
    price = quote["ask"] if sign == 1 else quote["bid"]
    if status == "ENTRY_CONFIRMED":
        if bars[-1]["time"] > setup["cursor"]:
            if bars[-1]["time"] != setup["cursor"] + STEP:
                transition(setup, "SETUP_INVALIDATED", now, "Monitoring missed a closed M15 candle")
                return
            setup["cursor"] = bars[-1]["time"]
            if sign * (bars[-1]["close"] - setup["breakout"]) < -setup["atr"] * policy.retest_atr:
                transition(setup, "SETUP_INVALIDATED", now, "M15 closed through the retest tolerance")
                return
        low, high = setup["levels"]["zone"]
        if sign * (price - (high if sign == 1 else low)) > 0:
            transition(setup, "ENTRY_MISSED", now, "Quote moved beyond the confirmed entry zone")
        elif not low <= price <= high:
            transition(setup, "SETUP_INVALIDATED", now, "Quote reversed outside the confirmed entry zone")
        return

    bar = bars[-1]
    if bar["time"] <= setup["cursor"]:
        return
    if bar["time"] != setup["cursor"] + STEP:
        transition(setup, "SETUP_INVALIDATED", now, "Monitoring missed a closed M15 candle")
        return
    # Confirmation requires a quote observed after the confirmation candle closed.
    if status == "WAIT_FOR_CONFIRMATION" and quote["quote_time"] < bar["time"] + STEP:
        return
    setup["cursor"] = bar["time"]
    # A candle already open at creation can establish a breakout when it closes.
    if bar["time"] + STEP <= setup["created_at"]:
        return

    level = setup["breakout"]
    tolerance = setup["atr"] * policy.retest_atr
    close = sign * (bar["close"] - level)
    if status == "WAIT_FOR_BREAKOUT":
        if close > 0 and sign * (bars[-2]["close"] - level) <= 0:
            transition(setup, "WAIT_FOR_RETEST", now, candle=bar["time"])
    elif close < -tolerance:
        transition(setup, "SETUP_INVALIDATED", now, "M15 closed through the retest tolerance")
    elif status == "WAIT_FOR_RETEST":
        if bar["low"] <= level + tolerance and bar["high"] >= level - tolerance:
            setup["retest_close"] = bar["close"]
            transition(setup, "WAIT_FOR_CONFIRMATION", now, candle=bar["time"])
    elif close > 0 and sign * (bar["close"] - max_or_min(sign, bar["open"], setup["retest_close"])) > 0:
        if now - bar["time"] - STEP > 60:
            transition(setup, "ENTRY_MISSED", now, "Confirmation candle was observed too late", bar["time"])
            return
        result, reason, levels = plan(setup, bars, hourly, quote, specification, policy)
        setup.update(levels=levels)
        transition(setup, result, now, reason, bar["time"])
        if result == "ENTRY_CONFIRMED":
            setup.update(confirmed_at=now, outcome={"status": "OBSERVING", "tp1_at": None})


def max_or_min(sign, first, second):
    return max(first, second) if sign == 1 else min(first, second)


def observe(setup, quote, now):
    """Sample executable exit quotes after confirmation, with no assumed fill."""
    outcome = setup["outcome"]
    if now >= setup["confirmed_at"] + 86400:
        outcome.update(status="OBSERVATION_ENDED", at=now)
        return
    if quote is None or quote["quote_time"] <= outcome.get("last_quote_at", setup["confirmed_at"]):
        return
    sign = 1 if setup["direction"] == "BUY" else -1
    price = quote["bid"] if sign == 1 else quote["ask"]
    levels = setup["levels"]
    stamp = quote["quote_time"]
    outcome["last_quote_at"] = stamp
    if sign * (price - levels["stop"]) <= 0:
        outcome.update(status="STOP_OBSERVED", at=stamp)
    elif sign * (price - levels["tp2"]) >= 0:
        outcome.update(status="TP2_OBSERVED", at=stamp, tp1_at=outcome["tp1_at"] or stamp)
    elif outcome["tp1_at"] is None and sign * (price - levels["tp1"]) >= 0:
        outcome["tp1_at"] = stamp


def easy_trade_stops(bars, quote, spec, now, scheduled_gap):
    """Direction-independent stops from verified closed M15 market structure."""
    issue = check_bars(bars, STEP, now, scheduled_gap)
    if issue:
        return {"issue": issue, "stops": {}}
    # Do not accept a previous candle during the ingestion grace period.
    if bars[-1]["time"] + STEP != int(now // STEP) * STEP:
        return {"issue": "Waiting for the latest closed M15 candle", "stops": {}}
    volatility = atr(bars)
    if not valid_price(volatility):
        return {"issue": "M15 ATR is unavailable", "stops": {}}
    spread = quote["ask"] - quote["bid"]
    policy = Policy()
    if spread > volatility * policy.max_spread_atr:
        return {"issue": "Spread exceeds M15 ATR limit", "stops": {}}
    tick = spec["tick_size"]
    distance = spec["point"] * spec["stops_level"]
    stops = {}
    recent = bars[-35:]
    for side, sign, key in (("BUY", 1, "low"), ("SELL", -1, "high")):
        pivots = structure(recent, key, -sign)
        if not pivots:
            continue
        index, level = pivots[-1]
        # Reject a broken pivot; do not search for a tighter affordable stop.
        if any(sign * (bar[key] - level) < 0 for bar in recent[index+1:]):
            continue
        exit_price = quote["bid"] if sign == 1 else quote["ask"]
        if sign * (exit_price - level - (spread if sign == -1 else 0)) <= 0:
            continue
        raw = level - sign * volatility * policy.stop_atr + (spread if sign == -1 else 0)
        stop = round((floor(raw/tick) if sign == 1 else ceil(raw/tick))*tick, 8)
        if valid_price(stop) and sign * (exit_price-stop) > distance:
            stops[side] = stop
    return {"issue": None if stops else "No unbroken recent M15 swing is available",
            "stops": stops, "atr": volatility, "candle_close": bars[-1]["time"] + STEP}
