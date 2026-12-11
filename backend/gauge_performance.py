"""Historical performance of saved XAUUSD provider and consensus gauges."""
from datetime import datetime, timedelta, timezone
from math import ceil, floor, isfinite
import logging

from django.core.cache import cache
from psycopg import Error
from rest_framework.decorators import api_view
from rest_framework.response import Response

from assistant.timescale_store import connection
from .h4_feed import POLICY as H4_POLICY

PROVIDERS = ("gemini", "groq", "cloudflare")
HORIZONS = {"Fundamental": 60, "M15": 15, "H1": 60, "H4": 240}
BUCKETS = ("bearish", "neutral", "bullish")
CANDLE_SECONDS = 900
LOOKBACK_DAYS = 90
MIN_SAMPLES = 30
LOG = logging.getLogger(__name__)


def stamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt.timestamp() if dt.tzinfo else None
    except ValueError:
        return None


def fresh(at, now, max_age):
    return at is not None and 0 <= now - at <= max_age


def bucket(score):
    return "bullish" if score > 20 else "bearish" if score < -20 else "neutral"


def historical_score(saved, frame, now, minimum_providers=2):
    eligible = []
    for created, report in saved.values():
        if frame == "Fundamental":
            if not fresh(created, now, 7200):
                continue
            headlines = report.get("headlines")
            if not isinstance(headlines, list) or not headlines or not all(
                isinstance(item, dict) and fresh(stamp(item.get("published")), now, 86400)
                for item in headlines
            ):
                continue
            assessment, as_of = report, created
        else:
            if frame == "H4" and report.get("h4_policy") != H4_POLICY:
                continue
            assessment = (report.get("timeframes") or {}).get(frame)
            if not isinstance(assessment, dict) or assessment.get("provisional"):
                continue
            as_of = stamp(assessment.get("as_of"))
            if not fresh(as_of, now, HORIZONS[frame] * 120):
                continue
        score = assessment.get("score")
        if type(score) is int and -100 <= score <= 100 and not assessment.get("stale"):
            eligible.append((as_of, score))
    if eligible and frame != "Fundamental":
        latest = max(as_of for as_of, _ in eligible)
        eligible = [(at, score) for at, score in eligible if at == latest]
    if len(eligible) < minimum_providers:
        return None
    # Match JavaScript Math.round, including negative half scores.
    return floor(sum(score for _, score in eligible) / len(eligible) + 0.5)


def observations(reports, candles, horizons, now, minimum_providers=2):
    saved = {}
    next_window = dict.fromkeys(horizons, 0)
    samples = {frame: [] for frame in horizons}
    for created, provider, report in reports:
        if created > now:
            break
        saved[provider] = created, report
        start = ceil(created / CANDLE_SECONDS) * CANDLE_SECONDS
        for frame in horizons:
            end = start + HORIZONS[frame] * 60
            if start < next_window[frame] or end > now:
                continue
            score = historical_score(saved, frame, created, minimum_providers)
            if score is None:
                continue
            opens = range(start, end, CANDLE_SECONDS)
            if not all(at in candles for at in opens):
                continue
            entry, exit_ = candles[start][0], candles[end - CANDLE_SECONDS][1]
            if entry <= 0 or exit_ <= 0:
                continue
            samples[frame].append((bucket(score), (exit_ > entry) - (exit_ < entry), 100 * (exit_ / entry - 1)))
            next_window[frame] = end
    return samples


def percentile(values, fraction):
    ordered = sorted(values)
    index = fraction * (len(ordered) - 1)
    lo, hi = floor(index), ceil(index)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (index - lo)


def summarize(samples):
    split = len(samples) * 7 // 10
    calibration, holdout = samples[:split], samples[split:]
    probabilities = {}
    for category in BUCKETS:
        outcomes = [move for label, move, _ in calibration if label == category]
        returns = [change for label, _, change in calibration if label == category]
        probabilities[category] = {
            "samples": len(outcomes),
            "up": 100 * outcomes.count(1) / len(outcomes) if len(outcomes) >= MIN_SAMPLES else None,
            "return_percentiles": {key: percentile(returns, fraction) for key, fraction in (("p10", .1), ("p50", .5), ("p90", .9))} if len(returns) >= MIN_SAMPLES else None,
        }
    calls = [(label, move) for label, move, _ in holdout if label != "neutral"]
    correct = sum(move == (1 if label == "bullish" else -1) for label, move in calls)
    return {
        "probabilities": probabilities,
        "accuracy": 100 * correct / len(calls) if len(calls) >= MIN_SAMPLES else None,
        "accuracy_samples": len(calls),
        "observations": len(samples),
    }


def comparison_series(reports, candles, frame, now, reference_bars=None, diagnostics=None, limit=40):
    """Walk-forward reconstruction: only matured earlier windows calibrate each forecast.
    Reference is the report's verified close, never the future window's opening price.
    """
    horizon = HORIZONS[frame] * 60
    history = {category: [] for category in BUCKETS}
    pending = []
    points = []
    next_start = 0
    accepted = 0
    rejected_reference = 0
    for created, provider, report in reports:
        if created > now:
            break
        while pending and pending[0][0] <= created:
            _, category, change = pending.pop(0)
            history[category].append(change)
        score = historical_score({provider: (created, report)}, frame, created, 1)
        if score is None:
            continue
        assessment = report["timeframes"][frame]
        as_of = stamp(assessment.get("as_of"))
        reference = (report.get("reference_closes") or {}).get(frame)
        if not isinstance(reference, (int, float)) or not isfinite(reference) or reference <= 0 or as_of is None:
            continue
        anchor = (reference_bars.get(int(as_of)) if reference_bars is not None
                  else (candles.get(int(as_of) - CANDLE_SECONDS) or (None, None))[1])
        if anchor is None or abs(anchor - reference) > .00001:
            rejected_reference += 1
            continue
        start = ceil(created / CANDLE_SECONDS) * CANDLE_SECONDS
        end = start + horizon
        if start < next_start or end > now:
            continue
        if not all(at in candles for at in range(start, end, CANDLE_SECONDS)):
            continue
        actual = candles[end - CANDLE_SECONDS][1]
        if not isfinite(actual) or actual <= 0:
            continue
        category = bucket(score)
        prior = history[category]
        if len(prior) >= MIN_SAMPLES:
            predicted = reference * (1 + percentile(prior, .5) / 100)
            points.append({"created_at": datetime.fromtimestamp(created, timezone.utc).isoformat(),
                           "target_at": datetime.fromtimestamp(end, timezone.utc).isoformat(),
                           "predicted_close": round(predicted, 6), "actual_close": actual,
                           "reference_close": reference, "score": score, "samples": len(prior)})
        accepted += 1
        pending.append((end, category, 100 * (actual / reference - 1)))
        next_start = end
    if diagnostics is not None:
        diagnostics.update(completed_windows=accepted, reference_mismatches=rejected_reference,
                           calibration_counts={key: len(values) for key, values in history.items()}, minimum_samples=MIN_SAMPLES)
    return points if limit is None else points[-limit:]


def synchronized_comparisons(series_by_provider, limit=40):
    """Only identical target windows with identical realized prices are comparable."""
    indexes = {
        provider: {point["target_at"]: point for point in series_by_provider.get(provider, [])}
        for provider in PROVIDERS
    }
    common = set.intersection(*(set(index) for index in indexes.values()))
    rows = []
    for target in sorted(common):
        points = {provider: indexes[provider][target] for provider in PROVIDERS}
        actual = points[PROVIDERS[0]]["actual_close"]
        if not isfinite(actual) or actual <= 0 or any(
            point["actual_close"] != actual or not isfinite(point["predicted_close"])
            for point in points.values()
        ):
            continue
        rows.append({"target_at": target, "actual_close": actual,
                     "predictions": {provider: point["predicted_close"] for provider, point in points.items()},
                     "created_at": {provider: point["created_at"] for provider, point in points.items()}})
    rows = rows[-limit:]
    return {"series": rows, "samples": len(rows),
            "provider_counts": {provider: len(index) for provider, index in indexes.items()},
            "mae": {provider: sum(abs(row["predictions"][provider] - row["actual_close"]) for row in rows) / len(rows)
                    if rows else None for provider in PROVIDERS}}


def calculate(conn, now):
    since = now - timedelta(days=LOOKBACK_DAYS)
    reports = {"fundamental": [], "technical": []}
    for provider in PROVIDERS:
        sentiment_table = "sentiment_history" if provider == "gemini" else f"{provider}_sentiment_history"
        for key, table in (("fundamental", sentiment_table), ("technical", f"{provider}_skill_reports")):
            fields = (
                "jsonb_build_object('score',payload->'score','headlines',payload->'headlines')"
                if key == "fundamental" else
                "jsonb_build_object('timeframes',payload->'timeframes',"
                "'h4_policy',payload#>'{evidence,technical,H4,continuity_policy}',"
                "'reference_closes',jsonb_build_object('M15',payload#>'{evidence,technical,M15,close}',"
                "'H1',payload#>'{evidence,technical,H1,close}','H4',payload#>'{evidence,technical,H4,close}'))"
            )
            rows = conn.execute(f"SELECT created_at,{fields} FROM {table} WHERE created_at BETWEEN %s AND %s",
                                (since, now))
            reports[key].extend((at.timestamp(), provider, report) for at, report in rows)
    candles = {
        int(at.timestamp()): (opening, close)
        for at, opening, close in conn.execute(
            """SELECT time,open,close FROM market_bars
               WHERE symbol='XAUUSD_l' AND timeframe='M15' AND source='ea_utc' AND time BETWEEN %s AND %s""",
            (since, now),
        )
    }
    # Match reference closes to each report's own verified timeframe, including broker-native H4.
    reference_bars = {"M15": {at + CANDLE_SECONDS: close for at, (_, close) in candles.items()},
                      "H1": {}, "H4": {}}
    for at, close in conn.execute("""SELECT time,close FROM market_bars
        WHERE symbol='XAUUSD_l' AND timeframe='H1' AND source='ea_utc'
        AND time BETWEEN %s AND %s""", (since, now)):
        reference_bars["H1"][int(at.timestamp()) + 3600] = close
    for at, close in conn.execute("""SELECT b.utc_open,b.close FROM recovery_native_bars b
        LEFT JOIN recovery_conflicts c ON c.timeframe=b.timeframe AND c.utc_open=b.utc_open
        WHERE b.timeframe='H4' AND b.grid='broker_h4' AND c.utc_open IS NULL
        AND b.utc_open BETWEEN %s AND %s
        AND b.received_at >= b.utc_open + interval '4 hours' AND b.received_at <= %s""",
        (since, now, now)):
        reference_bars["H4"][int(at.timestamp()) + 14400] = close
    frames = {}
    providers = {provider: {} for provider in PROVIDERS}
    all_series = {frame: {} for frame in ("M15", "H1", "H4")}
    for key, horizons in (("fundamental", ("Fundamental",)), ("technical", ("M15", "H1", "H4"))):
        saved = sorted(reports[key], key=lambda record: (record[0], record[1]))
        data = observations(saved, candles, horizons, now.timestamp())
        frames.update({frame: summarize(samples) for frame, samples in data.items()})
        for provider in PROVIDERS:
            own_reports = [record for record in saved if record[1] == provider]
            own_data = observations(own_reports, candles, horizons, now.timestamp(), minimum_providers=1)
            providers[provider].update({frame: summarize(samples) for frame, samples in own_data.items()})
            if key == "technical":
                for frame in horizons:
                    diagnostic = {}
                    points = comparison_series(
                        own_reports, candles, frame, now.timestamp(), reference_bars[frame], diagnostic, limit=None)
                    all_series[frame][provider] = points
                    providers[provider][frame]["series"] = points[-40:]
                    providers[provider][frame]["comparison_diagnostics"] = diagnostic
    return {"frames": frames, "providers": providers,
            "synchronized": {frame: synchronized_comparisons(series) for frame, series in all_series.items()},
            "lookback_days": LOOKBACK_DAYS, "minimum_samples": MIN_SAMPLES}


@api_view(["GET"])
def performance(request):
    try:
        result = cache.get("gauge-performance-v6")
        if result is None:
            with connection() as conn:
                result = calculate(conn, datetime.now(timezone.utc))
            cache.set("gauge-performance-v6", result, 300)
    except Error:
        LOG.exception("Could not calculate gauge performance")
        return Response({"detail": "Historical gauge performance is unavailable"}, status=503)
    return Response(result)
