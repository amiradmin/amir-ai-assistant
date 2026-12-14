"""On-demand read-only adaptive noise research."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.kalman_adaptive import evaluate
from .kalman_analysis import INTERVALS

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
