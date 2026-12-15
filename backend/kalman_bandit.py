"""Bounded on-demand Kalman bandit research."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection

@api_view(["GET"])
def research(request):
    from assistant.kalman_bandit import evaluate
    from threadpoolctl import threadpool_limits
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V1 supports M15 only"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        result=evaluate(bars)
    return Response(dict(result,timeframe="M15",bars=len(bars)))


@api_view(["GET"])
def sequential_research(request):
    from assistant.kalman_qlearning import evaluate
    from threadpoolctl import threadpool_limits
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V2 supports M15 only"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        result=evaluate(bars)
    return Response(dict(result,timeframe="M15",bars=len(bars)))


@api_view(["GET"])
def dqn_research(request):
    from assistant.kalman_dqn import evaluate
    from threadpoolctl import threadpool_limits
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V3 supports M15 only"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        result=evaluate(bars)
    return Response(dict(result,timeframe="M15",bars=len(bars)))


@api_view(["GET"])
def dqn_v4_research(request):
    from assistant.kalman_dqn_v4 import evaluate
    from threadpoolctl import threadpool_limits
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V4 supports M15 only"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        result=evaluate(bars)
    return Response(dict(result,timeframe="M15",bars=len(bars)))


@api_view(["GET"])
def dqn_v5_research(request):
    from assistant.kalman_dqn_v5 import evaluate
    from math import isfinite
    from threadpoolctl import threadpool_limits
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V5 supports M15 only"},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        result=evaluate(bars,cost=cost)
    return Response(dict(result,timeframe="M15",bars=len(bars)))


@api_view(["GET"])
def residual_v6_research(request):
    from assistant.kalman_residual_v6 import evaluate
    from threadpoolctl import threadpool_limits
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V6 supports M15 only"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
          FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
          AND time<=clock_timestamp()-interval '15 minutes'
          ORDER BY time DESC LIMIT 6000""").fetchall()
    bars=[dict(zip(("time","close","source"),r)) for r in reversed(raw)]
    with threadpool_limits(limits=1):
        result=evaluate(bars)
    return Response(dict(result,timeframe="M15",bars=len(bars)))
