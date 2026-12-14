"""Bounded historical directional research endpoint."""
from math import isfinite
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from .kalman_analysis import INTERVALS

@api_view(["GET"])
def research(request):
    from assistant.kalman_directional import evaluate
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    step=INTERVALS[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","close","source"),row)) for row in reversed(raw)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(bars,step,cost)
    return Response(dict(result,timeframe=frame,bars=len(bars)))


@api_view(["GET"])
def feature_research(request):
    from assistant.kalman_feature_research import evaluate
    frame=request.query_params.get("timeframe","M15")
    if frame not in INTERVALS:
        return Response({"detail":"Invalid timeframe"},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    step=INTERVALS[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
    bars=[dict(zip(("time","open","high","low","close","volume","source"),row)) for row in reversed(raw)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(bars,step,cost)
    return Response(dict(result,timeframe=frame,bars=len(bars)))
