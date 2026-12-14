"""Immutable forecast origins and automatic closed-bar evaluation."""
from datetime import datetime, timezone
from math import isfinite
from zoneinfo import ZoneInfo
from psycopg.types.json import Jsonb
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection, fetch_bars
from assistant.gemini.evidence import technical_evidence, litefinance_session_gap
from assistant.gemini.forecast import recent_features, HORIZONS
from . import recovery
from assistant.replay_risk import atr_exit

PROVIDERS = ("gemini", "groq", "cloudflare")
ALL_MODELS = (*PROVIDERS, "ridge", "lightgbm", "xgboost", "lstm", "gru", "arima", "kalman", "ensemble")
STEP = 900

def utc(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc)

def snapshot(conn, now):
    # Called in repeatable-read transaction: identical technical evidence for all providers.
    origin = int(now.timestamp()) // STEP * STEP
    bars = {tf: fetch_bars(conn, "XAUUSD_l", tf, 500) for tf in ("M1", "M5", "M15", "H1")}
    bars = {tf: [b for b in rows if b["time"] + {"M1":60,"M5":300,"M15":900,"H1":3600}[tf] <= origin]
            for tf, rows in bars.items()}
    m15 = bars["M15"]
    if not m15 or m15[-1]["time"] + STEP != origin or m15[-1]["source"] != "ea_utc":
        return None
    receipt = conn.execute("""SELECT 1 FROM market_ingestion_events WHERE symbol='XAUUSD_l'
        AND timeframe='M15' AND candle_open=%s AND source='ea_utc'
        AND received_at BETWEEN %s AND %s LIMIT 1""", (utc(origin-STEP), utc(origin), now)).fetchone()
    if not receipt:
        return None
    technical = {tf: technical_evidence(bars[tf], minutes, now, litefinance_session_gap)
                 for tf, minutes in (("M15",15), ("H1",60))}
    technical["H4"] = recovery.h4_status(conn, now)
    for tf in ("M15","H1"):
        # Do not publish numerical forecasts from unverified contiguous input.
        count = technical[tf].get("contiguous_bars", 0)
        if not count or any(b["source"] not in ("ea_utc","ea_corrected_utc") for b in bars[tf][-count:]):
            technical[tf]["stale"] = True
    if technical["M15"].get("status") != "AVAILABLE" or technical["M15"].get("stale"):
        return None
    local = utc(origin)
    context = {"origin": origin, "reference_close": m15[-1]["close"],
               "snapshot_at": now.isoformat(),
               "london_hour": local.astimezone(ZoneInfo("Europe/London")).hour,
               "new_york_hour": local.astimezone(ZoneInfo("America/New_York")).hour,
               "utc_weekday": local.weekday(),
               "recent": {tf: recent_features(rows, {"M1":60,"M5":300,"M15":900,"H1":3600}[tf], origin)
                          for tf, rows in bars.items()}}
    # Same saved headline context, no additional AI calls or unverified external prices.
    news = conn.execute("SELECT created_at,payload FROM sentiment_history ORDER BY created_at DESC LIMIT 1").fetchone()
    from assistant.gemini.evidence import fundamental_evidence
    fundamental = fundamental_evidence(news[1], news[0], now) if news and (now-news[0]).total_seconds() <= 7200 else {"status":"NO_FRESH_NEWS"}
    return {"symbol":"XAUUSD_l", "technical":technical, "fundamental":fundamental, "forecast_context":context}

def get_snapshot(conn, now):
    origin = int(now.timestamp()) // STEP * STEP
    conn.execute("SELECT pg_advisory_xact_lock(847166)")
    row = conn.execute("SELECT evidence FROM ai_forecast_snapshots WHERE origin=%s", (utc(origin),)).fetchone()
    if row:
        return row[0]
    data = snapshot(conn, now)
    if data:
        conn.execute("INSERT INTO ai_forecast_snapshots(origin,evidence) VALUES(%s,%s)", (utc(origin),Jsonb(data)))
    return data

def save_forecasts(conn, provider, report, now):
    for frame, row in report.get("forecasts", {}).items():
        # A forecast must be committed before its target closes; no backfill.
        if frame not in HORIZONS or provider not in PROVIDERS or now.timestamp() >= row["target"]:
            continue
        conn.execute("""INSERT INTO ai_direct_forecasts
            (provider,frame,origin,target,issued_at,model,reference_close,predicted_close,low,high)
            VALUES(%s,%s,%s,%s,clock_timestamp(),%s,%s,%s,%s,%s)
            ON CONFLICT(provider,frame,origin) DO NOTHING""",
            (provider,frame,utc(row["origin"]),utc(row["target"]),report["model"],row["reference_close"],
             row["predicted_close"],row["low"],row["high"]))

def evaluate(conn, now):
    # Only complete verified M15 windows, all candles closed and audited after closure.
    conn.execute("""UPDATE ai_direct_forecasts f SET actual_close=b.close,evaluated_at=clock_timestamp()
        FROM market_bars b
        WHERE f.actual_close IS NULL AND f.target<=%s AND b.symbol='XAUUSD_l'
        AND b.timeframe='M15' AND b.source='ea_utc' AND b.time=f.target-interval '15 minutes'
        AND NOT EXISTS (SELECT 1 FROM generate_series(f.origin,f.target-interval '15 minutes',interval '15 minutes') AS g(t)
          WHERE NOT EXISTS (SELECT 1 FROM market_bars m WHERE m.symbol='XAUUSD_l' AND m.timeframe='M15'
             AND m.source='ea_utc' AND m.time=g.t
             AND EXISTS(SELECT 1 FROM market_ingestion_events e WHERE e.symbol=m.symbol AND e.timeframe=m.timeframe
               AND e.candle_open=m.time AND e.source='ea_utc' AND e.received_at>=m.time+interval '15 minutes' AND e.received_at<=%s)))""", (now,now))

def metrics(rows):
    n=len(rows)
    if not n:
        return {"samples":0,"mae":None,"baseline_mae":None,"direction_accuracy":None,"range_coverage":None}
    return {"samples":n,"mae":sum(abs(r[0]-r[1]) for r in rows)/n,
            "baseline_mae":sum(abs(r[2]-r[1]) for r in rows)/n,
            "direction_accuracy":100*sum((r[0]>r[2])-(r[0]<r[2]) == (r[1]>r[2])-(r[1]<r[2]) for r in rows)/n,
            "range_coverage":100*sum(r[3]<=r[1]<=r[4] for r in rows)/n}

def trading_replay(rows, cost=0.50, managed=False):
    """Fixed one-ounce forecast-direction replay, no overlapping positions."""
    pnl = []
    skipped = 0
    last_exit = None
    exits = {}
    for row in rows:
        predicted, actual, reference, issued, target, entry_time, entry = row[:7]
        if (entry_time is None or entry is None or
            not all(isfinite(x) and x > 0 for x in (predicted, actual, reference, entry)) or
            not issued < entry_time < target or
            (last_exit is not None and entry_time < last_exit)):
            skipped += 1
            continue
        # Direction chosen at issue, never from the realized entry or outcome.
        direction = (predicted > reference) - (predicted < reference)
        if abs(predicted - reference) <= cost or not direction:
            skipped += 1
            continue
        reason = "time"
        if managed:
            atr, bars = row[7:]
            result = atr_exit(entry, direction, atr, bars) if atr is not None else None
            if result is None:
                skipped += 1
                continue
            actual, reason, _ = result
        pnl.append(direction * (actual - entry) - cost)
        exits[reason] = exits.get(reason, 0) + 1
        # Reserve full forecast horizon in both modes for comparable overlap rules.
        last_exit = target
    n = len(pnl)
    if not n:
        return {"trades": 0, "skipped": skipped, "net": None}
    gross_profit = sum(x for x in pnl if x > 0)
    gross_loss = -sum(x for x in pnl if x < 0)
    equity = peak = drawdown = 0.0
    curve = [0.0]
    for x in pnl:
        equity += x
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
        curve.append(equity)
    mean = equity / n
    sd = (sum((x-mean)**2 for x in pnl)/(n-1))**0.5 if n > 1 else 0
    return {"trades": n, "skipped": skipped, "net": equity, "win_rate": 100*sum(x>0 for x in pnl)/n,
            "profit_factor": gross_profit/gross_loss if gross_loss else None,
            "expectancy": mean, "drawdown": drawdown, "trade_mean_sd": mean/sd if sd else None,
            "curve": curve, "exits": exits}


def forecast_replays(conn):
    # First audited M1 open strictly after issuance. Exit at recorded target close.
    # Require the entire remaining M1 window to be contiguous and audited.
    rows = conn.execute("""WITH recent AS (
        SELECT f.*, date_trunc('minute', issued_at)+interval '1 minute' AS entry_time
        FROM ai_direct_forecasts f WHERE actual_close IS NOT NULL
          AND target >= now()-interval '30 days'
    ), limited AS (
        SELECT *, row_number() OVER (PARTITION BY provider,frame ORDER BY origin DESC) AS rn FROM recent
    )
    SELECT f.provider,f.frame,f.predicted_close,f.actual_close,f.reference_close,f.issued_at,f.target,
           b.time,b.open, atr.value, path.bars
    FROM limited f LEFT JOIN market_bars b ON b.symbol='XAUUSD_l' AND b.timeframe='M1'
      AND b.source='ea_utc' AND b.time=f.entry_time AND f.entry_time<f.target
      AND NOT EXISTS (
        SELECT 1 FROM generate_series(f.entry_time,f.target-interval '1 minute',interval '1 minute') g(t)
        WHERE NOT EXISTS (SELECT 1 FROM market_bars m WHERE m.symbol='XAUUSD_l' AND m.timeframe='M1'
          AND m.source='ea_utc' AND m.time=g.t
          AND EXISTS (SELECT 1 FROM market_ingestion_events e WHERE e.symbol=m.symbol AND e.timeframe=m.timeframe
            AND e.candle_open=m.time AND e.source='ea_utc' AND e.received_at>=m.time+interval '1 minute'
            AND e.received_at<=now()))
      )
    LEFT JOIN LATERAL (
        SELECT CASE WHEN count(*)=14 AND min(time)=f.origin-interval '210 minutes'
                    THEN avg(greatest(high-low,abs(high-prev),abs(low-prev))) END AS value
        FROM (
          SELECT time,high,low,lag(close) OVER (ORDER BY time) AS prev
          FROM market_bars m WHERE m.symbol='XAUUSD_l' AND m.timeframe='M15'
            AND m.source='ea_utc' AND m.time>=f.origin-interval '225 minutes' AND m.time<f.origin
            AND EXISTS (SELECT 1 FROM market_ingestion_events e WHERE e.symbol=m.symbol AND e.timeframe=m.timeframe
              AND e.candle_open=m.time AND e.source='ea_utc' AND e.received_at>=m.time+interval '15 minutes'
              AND e.received_at<=f.issued_at)
        ) a WHERE prev IS NOT NULL
    ) atr ON b.time IS NOT NULL
    LEFT JOIN LATERAL (
        SELECT jsonb_agg(jsonb_build_array(m.open,m.high,m.low,m.close) ORDER BY m.time) AS bars
        FROM market_bars m WHERE m.symbol='XAUUSD_l' AND m.timeframe='M1' AND m.source='ea_utc'
          AND m.time>=b.time AND m.time<f.target
    ) path ON b.time IS NOT NULL
    WHERE f.rn<=100 ORDER BY f.provider,f.frame,f.issued_at""").fetchall()
    grouped = {}
    for provider,frame,*row in rows:
        grouped.setdefault(frame,{}).setdefault(provider,[]).append(row)
    return {frame:{provider:{str(cost):dict(trading_replay(items,cost), managed=trading_replay(items,cost,managed=True)) for cost in (0.25,0.5,1.0)}
                   for provider,items in providers.items()} for frame,providers in grouped.items()}


@api_view(["GET"])
def performance(request):
    with connection() as conn:
        results = {}
        for frame in HORIZONS:
            results[frame] = {}
            for provider in ALL_MODELS:
                rows = conn.execute("""SELECT predicted_close,actual_close,reference_close,low,high,origin,target,issued_at,model,metadata,evaluated_at
                    FROM ai_direct_forecasts WHERE provider=%s AND frame=%s ORDER BY origin DESC LIMIT 100""", (provider,frame)).fetchall()
                complete = [r for r in rows if r[1] is not None]
                results[frame][provider] = dict(metrics(complete), pending=sum(r[1] is None for r in rows),
                    series=[{"target_at":r[6].isoformat(),"predicted_close":r[0],"actual_close":r[1],"reference_close":r[2],"origin_at":r[5].isoformat(),"issued_at":r[7].isoformat(),"evaluated_at":r[10].isoformat() if r[10] else None} for r in reversed(complete[:40])],
                    latest= dict(zip(("prediction","actual","reference","low","high","origin","target","issued_at","model","metadata"), rows[0])) if rows else None)
        training={frame:{} for frame in HORIZONS}
        for model,frame,updated,payload in conn.execute("SELECT model,frame,updated_at,payload FROM ai_model_training_status"):
            if frame in training:
                training[frame][model]=dict(payload,updated_at=updated.isoformat())
        replays = forecast_replays(conn) if request.query_params.get("replay") == "1" else None
        return Response({"training":training,"frames":results,"replays":replays,"method":"DIRECT_RECORDED","evaluated_at":datetime.now(timezone.utc).isoformat()})

def main():
    import time, logging
    while True:
        try:
            with connection() as conn:
                evaluate(conn,datetime.now(timezone.utc))
        except Exception:
            logging.exception("Direct forecast evaluation failed")
        time.sleep(60)

if __name__ == "__main__":
    main()
