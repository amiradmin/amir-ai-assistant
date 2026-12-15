"""Bounded verified OHLC history for V15.1 browser replay."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection

FRAMES={"M5":300,"M15":900,"H1":3600,"H4":14400}

@api_view(["GET"])
def history(request):
    frame=request.query_params.get("timeframe","M15")
    if frame not in FRAMES:
        return Response({"detail":"Unsupported timeframe"},status=422)
    step=FRAMES[frame]
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
            AND time<=clock_timestamp()-(%s*interval '1 second')
            ORDER BY time DESC LIMIT 20000""",(frame,step)).fetchall()
    # Keep unverified rows as barriers; do not silently bridge them.
    bars=[dict(zip(("time","open","high","low","close","source"),r)) for r in reversed(raw)]
    return Response(dict(timeframe=frame,step=step,bars=bars,limit=20000,source="historical_replay"))
