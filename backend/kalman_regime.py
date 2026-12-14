"""Read-only live classification and historical regime comparison."""
import time
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection, fetch_bars
from assistant.kalman_regime import classify,evaluate,regime_profile,VERSION
from .kalman_analysis import INTERVALS

@api_view(["GET"])
def regime(request):
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    step=INTERVALS[frame]
    now=time.time()
    with connection() as conn:
        bars=fetch_bars(conn,"XAUUSD_l",frame,180)
    closed=[b for b in bars if b["time"]+step<=now]
    minimum,_,_=regime_profile(step)
    if not closed or not closed[-1]["time"]+step<=now<closed[-1]["time"]+2*step:
        state={"regime":"STALE_OR_MISSING_DATA","version":VERSION,"required":minimum}
    elif any(b.get("source")!="ea_utc" for b in closed[-minimum:]):
        state={"regime":"UNVERIFIED_SOURCE","version":VERSION,"required":minimum}
    else:
        state=classify(closed,step)
    return Response({"timeframe":frame,"current":state})

@api_view(["GET"])
def research(request):
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    step=INTERVALS[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 3000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),row)) for row in reversed(raw)]
    return Response(dict(evaluate(bars,step),timeframe=frame,bars=len(bars)))


@api_view(["GET"])
def specialists(request):
    from assistant.kalman_regime_ridge import evaluate as evaluate_specialists
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    step=INTERVALS[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),row)) for row in reversed(raw)]
    return Response(dict(evaluate_specialists(bars,step),timeframe=frame,bars=len(bars)))
