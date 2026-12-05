"""Evaluate quarantined observations against stored data, without applying repairs."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from .candle_rebuilder import H4, rebuild_h4
from .utc_normalizer import BROKER, MINUTES, SYMBOL, normalize
from .validator import PRICE, matches, stale, valid_ohlc


@dataclass(frozen=True)
class Evidence:
    timeframe: str
    server_time: int
    utc_time: datetime | None
    verdict: str
    prices: tuple
    reference: tuple | None = None
    m1_count: int | None = None
    complete_m1: bool | None = None
    reference_source: str | None = None


def evaluate(conn, payload, received_at, now):
    if payload["symbol"] != SYMBOL or payload["server"] != BROKER:
        return "unsupported_source", []
    if stale(received_at, now):
        return "stale_probe", []

    observations = {}
    for bar in payload["bars"]:
        key = bar["timeframe"], bar["server_time"]
        observations.setdefault(key, set()).add(tuple(bar[k] for k in PRICE))

    results = []
    for (tf, raw), variants in sorted(observations.items()):
        for prices in sorted(variants):
            utc = None
            try:
                utc = normalize(raw, payload["offset_minutes"], tf)
            except ValueError as exc:
                results.append(Evidence(tf, raw, None, str(exc), prices))
                continue

            if not valid_ohlc(prices):
                result = Evidence(tf, raw, utc, "invalid_ohlc", prices)
            elif utc + timedelta(minutes=MINUTES[tf]) > received_at:
                result = Evidence(tf, raw, utc, "not_closed", prices)
            elif len(variants) > 1:
                result = Evidence(tf, raw, utc, "conflicting_probe_prices", prices)
            elif tf == "H4":
                result = evaluate_h4(conn, raw, utc, prices)
            else:
                result = evaluate_direct(conn, tf, raw, utc, prices)
            results.append(result)
    return "processed", results


def evaluate_direct(conn, tf, raw, utc, prices):
    row = conn.execute(
        """SELECT open,high,low,close,source FROM market_bars
           WHERE symbol=%s AND timeframe=%s AND time=%s""",
        (SYMBOL, tf, utc),
    ).fetchone()
    if row is None:
        return Evidence(tf, raw, utc, "pending_missing", prices)
    reference = tuple(row[:4])
    if not matches(prices, reference):
        verdict = "conflicting_ohlc"
    elif row[4] == "historical_csv":
        verdict = "historical_match"
    else:
        verdict = "unverified_reference"
    return Evidence(tf, raw, utc, verdict, prices, reference, reference_source=row[4])


def evaluate_h4(conn, raw, utc, prices):
    rows = conn.execute(
        """SELECT time,open,high,low,close FROM market_bars
           WHERE symbol=%s AND timeframe='M1' AND source='historical_csv'
           AND time >= %s AND time < %s ORDER BY time""",
        (SYMBOL, utc, utc + H4),
    ).fetchall()
    reference, complete = rebuild_h4(utc, [(row[0], tuple(row[1:])) for row in rows])
    if reference is None:
        verdict = "insufficient_m1"
    elif not complete:
        verdict = "partial_m1_match" if matches(prices, reference) else "partial_m1_mismatch"
    elif matches(prices, reference):
        verdict = "verified_h4_candidate"
    else:
        verdict = "conflicting_ohlc"
    return Evidence("H4", raw, utc, verdict, prices, reference, len(rows), complete, "historical_csv_m1")
