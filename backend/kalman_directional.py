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


@api_view(["GET"])
def multiframe_research(request):
    from assistant.kalman_multiframe import evaluate, CONTEXT, STEPS
    frame=request.query_params.get("timeframe","M15")
    if frame!="M15":
        return Response({"detail":"Multi-timeframe V1 targets M15 only"},status=422)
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
            ORDER BY time DESC LIMIT 20000""").fetchall()
        primary=[dict(zip(("time","close","source"),row)) for row in reversed(raw)]
        contexts={}
        if primary:
            first,last=primary[0]["time"],primary[-1]["time"]+900
            for f in CONTEXT:
                step=STEPS[f]
                rows=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
                    FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
                    AND time>=to_timestamp(%s) AND time<=to_timestamp(%s)
                    ORDER BY time DESC LIMIT 350000""",(f,first-80*step,last-step)).fetchall()
                contexts[f]=[dict(zip(("time","close","source"),row)) for row in reversed(rows)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(primary,contexts,cost)
    return Response(dict(result,timeframe=frame,bars=len(primary),cost_bps=cost))


@api_view(["GET"])
def walkforward_research(request):
    from assistant.kalman_walkforward import evaluate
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
    return Response(dict(result,timeframe=frame,bars=len(bars),cost_bps=cost))


@api_view(["GET"])
def walkforward_v2(request):
    from assistant.kalman_walkforward_v2 import evaluate, CONFIGS
    from assistant.kalman_multiframe import STEPS
    frame=request.query_params.get("timeframe","M15")
    experiment=request.query_params.get("experiment","ADAPTIVE")
    if frame!="M15" or experiment not in CONFIGS:
        return Response({"detail":"Invalid M15 experiment","experiments":list(CONFIGS)},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
            AND time<=clock_timestamp()-interval '15 minutes'
            ORDER BY time DESC LIMIT 20000""").fetchall()
        primary=[dict(zip(("time","open","high","low","close","volume","source"),row)) for row in reversed(raw)]
        contexts={}
        if primary:
            first,last=primary[0]["time"],primary[-1]["time"]+900
            for f in sorted({k.split("_")[0] for k in CONFIGS[experiment] if k!="SHORT"}):
                step=STEPS[f]
                rows=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
                    FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
                    AND time>=to_timestamp(%s) AND time<=to_timestamp(%s)
                    ORDER BY time DESC LIMIT 350000""",(f,first-80*step,last-step)).fetchall()
                contexts[f]=[dict(zip(("time","close","source"),row)) for row in reversed(rows)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(primary,contexts,cost,experiment)
    return Response(dict(result,timeframe=frame,bars=len(primary),cost_bps=cost))


@api_view(["GET"])
def directional_v2(request):
    from assistant.kalman_walkforward_v2 import CONFIGS
    from assistant.kalman_directional_v2 import evaluate
    from assistant.kalman_multiframe import STEPS
    frame=request.query_params.get("timeframe","M15")
    experiment=request.query_params.get("experiment","ADAPTIVE")
    classifier=request.query_params.get("classifier","AUTO").upper()
    explain=request.query_params.get("explain","0")=="1"
    if classifier not in ("AUTO","LOGISTIC","GRADIENT_BOOSTING","XGBOOST","LIGHTGBM"):
        return Response({"detail":"Invalid classifier"},status=422)
    if frame!="M15" or experiment not in CONFIGS:
        return Response({"detail":"Invalid M15 experiment","experiments":list(CONFIGS)},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    try:
        margin=float(request.query_params.get("margin_bps","1"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid margin_bps"},status=422)
    if not isfinite(margin) or not 0<=margin<=100:
        return Response({"detail":"margin_bps must be between 0 and 100"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
            AND time<=clock_timestamp()-interval '15 minutes'
            ORDER BY time DESC LIMIT 20000""").fetchall()
        primary=[dict(zip(("time","open","high","low","close","volume","source"),row)) for row in reversed(raw)]
        contexts={}
        if primary:
            first,last=primary[0]["time"],primary[-1]["time"]+900
            for f in sorted({k.split("_")[0] for k in CONFIGS[experiment] if k!="SHORT"}):
                step=STEPS[f]
                rows=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
                    FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
                    AND time>=to_timestamp(%s) AND time<=to_timestamp(%s)
                    ORDER BY time DESC LIMIT 350000""",(f,first-80*step,last-step)).fetchall()
                contexts[f]=[dict(zip(("time","close","source"),row)) for row in reversed(rows)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(primary,contexts,cost,experiment,margin,classifier,explain)
    return Response(dict(result,timeframe=frame,bars=len(primary),cost_bps=cost))


@api_view(["GET"])
def ensemble_research(request):
    from assistant.kalman_walkforward_v2 import CONFIGS
    from assistant.kalman_ensemble import evaluate
    from assistant.kalman_multiframe import STEPS
    frame=request.query_params.get("timeframe","M15")
    experiment=request.query_params.get("experiment","ADAPTIVE_M5_H1")
    if frame!="M15" or experiment not in CONFIGS:
        return Response({"detail":"Invalid M15 experiment","experiments":list(CONFIGS)},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    try:
        margin=float(request.query_params.get("margin_bps","1"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid margin_bps"},status=422)
    if not isfinite(margin) or not 0<=margin<=100:
        return Response({"detail":"margin_bps must be between 0 and 100"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
            AND time<=clock_timestamp()-interval '15 minutes'
            ORDER BY time DESC LIMIT 20000""").fetchall()
        primary=[dict(zip(("time","open","high","low","close","volume","source"),row)) for row in reversed(raw)]
        contexts={}
        if primary:
            first,last=primary[0]["time"],primary[-1]["time"]+900
            for f in sorted({k.split("_")[0] for k in CONFIGS[experiment] if k!="SHORT"}):
                step=STEPS[f]
                rows=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
                    FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
                    AND time>=to_timestamp(%s) AND time<=to_timestamp(%s)
                    ORDER BY time DESC LIMIT 350000""",(f,first-80*step,last-step)).fetchall()
                contexts[f]=[dict(zip(("time","close","source"),row)) for row in reversed(rows)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(primary,contexts,cost,experiment,margin)
    return Response(dict(result,timeframe=frame,bars=len(primary),cost_bps=cost))


@api_view(["GET"])
def feature_selection(request):
    from assistant.kalman_walkforward_v2 import CONFIGS
    from assistant.kalman_feature_selection import evaluate
    from assistant.kalman_multiframe import STEPS
    classifier=request.query_params.get("classifier","XGBOOST").upper()
    try:
        horizon=int(request.query_params.get("horizon","5"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid horizon"},status=422)
    if classifier not in ("XGBOOST","LIGHTGBM") or horizon not in range(1,6):
        return Response({"detail":"Invalid classifier or horizon"},status=422)
    frame=request.query_params.get("timeframe","M15")
    experiment=request.query_params.get("experiment","ADAPTIVE_M5_H1")
    if frame!="M15" or experiment not in CONFIGS:
        return Response({"detail":"Invalid M15 experiment","experiments":list(CONFIGS)},status=422)
    try:
        cost=float(request.query_params.get("cost_bps","2"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid cost_bps"},status=422)
    if not isfinite(cost) or not 0<=cost<=100:
        return Response({"detail":"cost_bps must be between 0 and 100"},status=422)
    try:
        margin=float(request.query_params.get("margin_bps","1"))
    except (ValueError,TypeError):
        return Response({"detail":"Invalid margin_bps"},status=422)
    if not isfinite(margin) or not 0<=margin<=100:
        return Response({"detail":"margin_bps must be between 0 and 100"},status=422)
    with connection() as conn:
        raw=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,source
            FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe='M15'
            AND time<=clock_timestamp()-interval '15 minutes'
            ORDER BY time DESC LIMIT 20000""").fetchall()
        primary=[dict(zip(("time","open","high","low","close","volume","source"),row)) for row in reversed(raw)]
        contexts={}
        if primary:
            first,last=primary[0]["time"],primary[-1]["time"]+900
            for f in sorted({k.split("_")[0] for k in CONFIGS[experiment] if k!="SHORT"}):
                step=STEPS[f]
                rows=conn.execute("""SELECT EXTRACT(EPOCH FROM time)::BIGINT,close,source
                    FROM market_bars WHERE symbol='XAUUSD_l' AND timeframe=%s
                    AND time>=to_timestamp(%s) AND time<=to_timestamp(%s)
                    ORDER BY time DESC LIMIT 350000""",(f,first-80*step,last-step)).fetchall()
                contexts[f]=[dict(zip(("time","close","source"),row)) for row in reversed(rows)]
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1):
        result=evaluate(primary,contexts,cost,experiment,margin,classifier,horizon)
    if result.get("status")=="RESEARCH_ONLY":
        import json, os, uuid
        from pathlib import Path
        from datetime import datetime, timezone
        run_id=uuid.uuid4().hex
        result["run_id"]=run_id
        result["created_at"]=datetime.now(timezone.utc).isoformat()
        result["data_last_close"]=primary[-1]["time"]+900 if primary else None
        try:
            directory=Path("/app/artifacts/feature_selection")
            directory.mkdir(parents=True,exist_ok=True)
            result["persisted"]=True
            tmp=directory/(run_id+".tmp")
            tmp.write_text(json.dumps(result,allow_nan=False))
            os.replace(tmp,directory/(run_id+".json"))
        except (OSError,ValueError,TypeError):
            result["persisted"]=False
    return Response(dict(result,timeframe=frame,bars=len(primary),cost_bps=cost))
