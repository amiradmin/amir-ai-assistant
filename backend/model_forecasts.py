"""Train and issue experimental forecasts on fresh saved origins, then blend AI forecasts."""
import logging
import time
from datetime import datetime, timezone, timedelta
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection
from assistant.forecast_models import features, training_examples, fit_predict, ensemble_weights, MODELS, AI, HORIZONS

from assistant.forecast_cache import train_cached, sequence, NEURAL
from assistant.arima_forecast import contiguous_closes, forecast_arima, MIN_BARS

LOG=logging.getLogger(__name__)


def insert(conn, provider, frame, origin, target, reference, forecast, model, metadata):
    conn.execute("""INSERT INTO ai_direct_forecasts
        (provider,frame,origin,target,issued_at,model,reference_close,predicted_close,low,high,metadata)
        SELECT %s,%s,%s,%s,clock_timestamp(),%s,%s,%s,%s,%s,%s
        WHERE clock_timestamp()<%s
        ON CONFLICT(provider,frame,origin) DO NOTHING""",
        (provider,frame,origin,target,model,reference,forecast["predicted_close"],forecast["low"],forecast["high"],Jsonb(metadata),target))


def cycle(conn, now):
    # A single worker owns issuance; transactions never rewrite a recorded forecast.
    if not conn.execute("SELECT pg_try_advisory_lock(847168)").fetchone()[0]:
        return
    snapshot=conn.execute("""SELECT origin,evidence FROM ai_forecast_snapshots
        WHERE origin<=%s AND origin>%s ORDER BY origin DESC LIMIT 1""",(now,now-timedelta(minutes=10))).fetchone()
    if not snapshot:
        return
    origin,evidence=snapshot
    reference=evidence["forecast_context"]["reference_close"]
    cutoff=int(origin.timestamp())
    rows=conn.execute("""SELECT extract(epoch from time)::bigint,open,high,low,close,tick_volume
        FROM market_bars b WHERE symbol='XAUUSD_l' AND timeframe='M15'
        AND source IN ('ea_utc','ea_corrected_utc') AND time >= %s AND time+interval '15 minutes'<=%s
        ORDER BY time""",(origin-timedelta(days=120),origin)).fetchall()
    # All price inputs precede origin; no model forecast if the current reference disagrees.
    current=features(rows[-32:]) if rows and rows[-1][0]+900==cutoff and abs(rows[-1][4]-reference)<.00001 else None
    existing=set(conn.execute("SELECT provider,frame FROM ai_direct_forecasts WHERE origin=%s",(origin,)).fetchall())
    # First combine available AI forecasts, after all three arrive (no cherry-picking).
    for frame,horizon in HORIZONS.items():
        target=origin+timedelta(seconds=horizon)
        if ("ensemble",frame) in existing:
            continue
        ai_rows=conn.execute("""SELECT provider,predicted_close,low,high FROM ai_direct_forecasts
            WHERE origin=%s AND frame=%s AND provider=ANY(%s) AND reference_close=%s AND target=%s""",
            (origin,frame,list(AI),reference,target)).fetchall()
        if len(ai_rows)!=len(AI):
            continue
        # Match all providers on identical earlier targets, avoid overlapping evaluation windows.
        prior=conn.execute("""SELECT origin,target,provider,abs(predicted_close-actual_close)
            FROM ai_direct_forecasts WHERE frame=%s AND provider=ANY(%s) AND target<=%s
            AND evaluated_at<=%s AND actual_close IS NOT NULL ORDER BY origin DESC""",
            (frame,list(AI),origin,origin)).fetchall()
        grouped={}
        for o,t,p,e in prior:
            grouped.setdefault((o,t),{})[p]=e
        errors=[]
        boundary=origin
        for (o,t),e in sorted(grouped.items(),reverse=True):
            if t<=boundary and set(e)==set(AI):
                errors.append(e)
                boundary=o
                if len(errors)>=100:
                    break
        weights=ensemble_weights(errors,AI)
        blend={k:sum(weights[p]*v for p,*vals in ai_rows for v in [vals[i]]) for i,k in enumerate(("predicted_close","low","high"))}
        insert(conn,"ensemble",frame,origin,target,reference,blend,"adaptive-ai-v1",
               {"weights":weights,"shared_samples":len(errors),"method":"equal" if len(errors)<30 else "shrunk_inverse_mae"})
    conn.commit()
    # Kalman consumes frozen snapshot candles, not subsequently revised history.
    from assistant.kalman_forecast import forecast_kalman
    try:
        forecasts = forecast_kalman(evidence["forecast_context"], cutoff)
        for frame, horizon in HORIZONS.items():
            target = origin + timedelta(seconds=horizon)
            if ("kalman", frame) in existing or datetime.now(timezone.utc) >= target:
                continue
            forecast = forecasts.get(frame)
            if forecast:
                insert(conn, "kalman", frame, origin, target, reference, forecast,
                       "kalman-local-linear-v1",
                       {k:v for k,v in forecast.items() if k not in ("low","high","predicted_close")})
            conn.execute("""INSERT INTO ai_model_training_status(model,frame,updated_at,payload)
                VALUES('kalman',%s,clock_timestamp(),%s) ON CONFLICT(model,frame)
                DO UPDATE SET updated_at=EXCLUDED.updated_at,payload=EXCLUDED.payload""",
                (frame, Jsonb({"state":"READY" if forecast else "INSUFFICIENT_DATA",
                               "device":"CPU","samples":forecast.get("filter_samples",0) if forecast else 0})))
        conn.commit()
    except Exception:
        conn.rollback()
        LOG.exception("Kalman forecast failed")
    # ARIMA fits once per eligible origin, before heavier neural training.
    missing=[frame for frame,horizon in HORIZONS.items()
             if ("arima",frame) not in existing and datetime.now(timezone.utc)<origin+timedelta(seconds=horizon)]
    if missing:
        closes=contiguous_closes(rows,cutoff,reference)
        def arima_status(frame,payload):
            with connection() as status_conn:
                status_conn.execute("""INSERT INTO ai_model_training_status(model,frame,updated_at,payload)
                    VALUES('arima',%s,clock_timestamp(),%s) ON CONFLICT(model,frame)
                    DO UPDATE SET updated_at=EXCLUDED.updated_at,payload=EXCLUDED.payload""",(frame,Jsonb(payload)))
        try:
            for frame in missing:
                arima_status(frame,{"state":"TRAINING" if len(closes)>=MIN_BARS else "INSUFFICIENT_DATA",
                                    "device":"CPU","samples":len(closes)})
            forecasts=forecast_arima(closes,cutoff)
            for frame in missing:
                forecast=forecasts.get(frame)
                if forecast:
                    insert(conn,"arima",frame,origin,origin+timedelta(seconds=HORIZONS[frame]),reference,
                           forecast,"arima-111-v1",{k:v for k,v in forecast.items() if k not in ("low","high","predicted_close")})
                    conn.commit()
                    arima_status(frame,{"state":"READY","device":"CPU","samples":len(closes)})
                elif len(closes)>=MIN_BARS:
                    arima_status(frame,{"state":"FAILED","device":"CPU"})
        except Exception:
            conn.rollback()
            LOG.exception("ARIMA forecast failed")
            for frame in missing:
                arima_status(frame,{"state":"FAILED","device":"CPU"})
    if current is None:
        return
    for frame,horizon in HORIZONS.items():
        target=origin+timedelta(seconds=horizon)
        if datetime.now(timezone.utc)>=target:
            continue
        if all((name,frame) in existing for name in MODELS):
            continue
        datasets={}
        neural_current=sequence(rows[-32:])
        for name in MODELS:
            if (name,frame) in existing or datetime.now(timezone.utc)>=target:
                continue
            try:
                neural=name in NEURAL
                if neural not in datasets:
                    datasets[neural]=training_examples(rows,horizon,cutoff,sequence if neural else features)[:2]
                x,y=datasets[neural]
                def progress(**payload):
                    # Separate transaction so dashboard sees progress during training.
                    with connection() as status_conn:
                        status_conn.execute("""INSERT INTO ai_model_training_status(model,frame,updated_at,payload)
                            VALUES(%s,%s,clock_timestamp(),%s) ON CONFLICT(model,frame)
                            DO UPDATE SET updated_at=EXCLUDED.updated_at,payload=EXCLUDED.payload""",
                            (name,frame,Jsonb(payload)))
                forecast=train_cached(name,frame,x,y,neural_current if neural else current,reference,cutoff,progress)
                if forecast:
                    insert(conn,name,frame,origin,target,reference,forecast,name+"-v2",
                           {k:v for k,v in forecast.items() if k not in ("low","high","predicted_close")})
                    conn.commit()
            except Exception:
                conn.rollback()
                LOG.exception("Experimental %s %s forecast failed",name,frame)
                with connection() as status_conn:
                    status_conn.execute("""INSERT INTO ai_model_training_status(model,frame,updated_at,payload) VALUES(%s,%s,clock_timestamp(),%s) ON CONFLICT(model,frame) DO UPDATE SET updated_at=EXCLUDED.updated_at,payload=EXCLUDED.payload""",(name,frame,Jsonb({"state":"FAILED"})))


def main():
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            with connection() as conn:
                cycle(conn,datetime.now(timezone.utc))
        except Exception:
            LOG.exception("Model forecast cycle failed")
        time.sleep(60)

if __name__=="__main__":
    main()
