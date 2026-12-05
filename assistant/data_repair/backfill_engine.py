"""Evaluate quarantined observations against stored data, without applying repairs."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta

from .candle_rebuilder import M1, coverage, rebuild_h4
from .reference_archive import ARCHIVE_ID, Archive
from .session_calendar import Calendar
from .utc_normalizer import BROKER, MINUTES, SYMBOL, grid_valid, normalize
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
    verification: str | None = None
    rejection_reason: str | None = None
    grid: str | None = None
    coverage: dict | None = None
    csv_coverage: dict | None = None
    csv_reconstruction: tuple | None = None
    archive_reconstruction: tuple | None = None
    grid_valid: bool | None = None


def evaluate(conn, payload, received_at, now, archive=None, calendar=None):
    archive = archive or Archive()
    calendar = calendar or Calendar()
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
                results.append(Evidence(tf, raw, None, str(exc), prices, rejection_reason=str(exc),
                                        grid="broker" if tf == "H4" else None,
                                        grid_valid=False if tf == "H4" and str(exc) == "misaligned_timestamp" else None))
                continue

            if not valid_ohlc(prices):
                result = Evidence(tf, raw, utc, "invalid_ohlc", prices)
            elif utc + timedelta(minutes=MINUTES[tf]) > received_at:
                result = Evidence(tf, raw, utc, "not_closed", prices)
            elif len(variants) > 1:
                result = Evidence(tf, raw, utc, "conflicting_probe_prices", prices)
            elif tf == "H4":
                result = evaluate_h4(conn, raw, utc, prices, archive, calendar)
            else:
                result = evaluate_direct(conn, tf, raw, utc, prices, archive, calendar)
            if tf in ("M5", "M15", "H1") and result.verdict not in ("invalid_ohlc", "not_closed", "conflicting_probe_prices"):
                _, _, metric, _ = m1_coverage(conn, utc, MINUTES[tf], archive, calendar)
                result = replace(result, coverage=asdict(metric))
            results.append(result)
    return "processed", results


def evaluate_direct(conn, tf, raw, utc, prices, archive=None, calendar=None):
    archive = archive or Archive()
    row = conn.execute(
        """SELECT open,high,low,close,source FROM market_bars
           WHERE symbol=%s AND timeframe=%s AND time=%s""",
        (SYMBOL, tf, utc),
    ).fetchone()
    if row is None:
        return Evidence(tf, raw, utc, "pending_missing", prices, rejection_reason="no_stored_candle")
    reference = tuple(row[:4])
    source = row[4]
    verification = None
    independent = None
    reason = None
    if source == "historical_csv":
        verification = "historical_csv"
    elif source == "ea_corrected_utc":
        independent, complete = archive.bar(utc, MINUTES[tf], calendar)
        if complete and matches(reference, independent):
            verification = ARCHIVE_ID
        elif complete:
            reason = "archive_ohlc_mismatch"
        elif independent is not None and matches(reference, independent):
            reason = "partial_archive_ohlc_match"
        else:
            reason = "independent_archive_coverage_missing"
    else:
        reason = "unverified_source"

    if not matches(prices, reference):
        verdict = "conflicting_ohlc"
        reason = "probe_ohlc_mismatch"
    elif not verification:
        verdict = "unverified_reference"
    elif independent is not None and not matches(prices, independent):
        verdict, reason = "conflicting_ohlc", "probe_archive_ohlc_mismatch"
    else:
        verdict = "historical_match" if source == "historical_csv" else "verified_corrected_reference"
    return Evidence(tf, raw, utc, verdict, prices, reference, reference_source=source,
                    verification=verification, rejection_reason=reason, archive_reconstruction=independent)


def m1_coverage(conn, utc, minutes, archive, calendar):
    rows = conn.execute(
        """SELECT time,open,high,low,close,source FROM market_bars
           WHERE symbol=%s AND timeframe='M1' AND source IN ('historical_csv','ea_corrected_utc')
           AND time >= %s AND time < %s ORDER BY time""",
        (SYMBOL, utc, utc + minutes * M1),
    ).fetchall()
    csv_rows = []
    trusted_rows = []
    for t, *data in rows:
        prices, source = tuple(data[:4]), data[4]
        if (t - utc) % M1 or not valid_ohlc(prices):
            continue
        if source == "historical_csv":
            csv_rows.append((t, prices))
        elif not (independent := archive.at(t)) or not matches(prices, independent):
            continue
        trusted_rows.append((t, prices))
    witnessed = [t for t in (utc + i * M1 for i in range(minutes)) if archive.at(t)]
    csv_metric = coverage(utc, minutes, (t for t, _ in csv_rows), calendar, witnessed)
    metric = coverage(utc, minutes, (t for t, _ in trusted_rows), calendar, witnessed)
    return csv_rows, trusted_rows, metric, csv_metric


def evaluate_h4(conn, raw, utc, prices, archive=None, calendar=None):
    archive = archive or Archive()
    calendar = calendar or Calendar()
    csv_rows, rows, metric, csv_metric = m1_coverage(conn, utc, 240, archive, calendar)
    reference, _ = rebuild_h4(utc, rows, calendar)
    csv_reference, _ = rebuild_h4(utc, csv_rows, calendar)
    reason = None
    if reference is None:
        verdict, reason = "insufficient_m1", "no_verified_m1_reconstruction"
    elif not metric.complete:
        verdict = "partial_m1_match" if matches(prices, reference) else "partial_m1_mismatch"
        if metric.calendar_conflict:
            reason = "session_evidence_conflict"
        else:
            reason = "missing_active_m1" if metric.slots.get("active") else "unresolved_session_coverage"
        if verdict == "partial_m1_mismatch":
            reason += "_and_ohlc_mismatch"
    elif matches(prices, reference):
        verdict = "verified_h4_candidate"
    else:
        verdict, reason = "conflicting_ohlc", "reconstructed_ohlc_mismatch"
    uses_corrected = len(rows) != len(csv_rows)
    source = "historical_csv_m1" if csv_rows else None
    if uses_corrected:
        source = ("historical_csv_and_independently_verified_corrected_m1" if csv_rows
                  else "independently_verified_corrected_m1")
    return Evidence("H4", raw, utc, verdict, prices, reference, len(rows), metric.complete, source,
                    verification=ARCHIVE_ID if uses_corrected else None,
                    rejection_reason=reason, grid="broker", grid_valid=grid_valid(utc, "H4", "broker"), coverage=asdict(metric),
                    csv_coverage=asdict(csv_metric), csv_reconstruction=csv_reference)
