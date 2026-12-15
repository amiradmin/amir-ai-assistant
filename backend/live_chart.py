"""Read-only display quote, independent of order execution and closed bar ingestion."""
from math import isfinite
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.data_repair.offset_registry import BROKER

@api_view(["GET"])
def quote(request):
    with connection() as conn:
        now=conn.execute("SELECT EXTRACT(EPOCH FROM clock_timestamp())").fetchone()[0]
        rows=conn.execute("SELECT received_at,payload FROM ea_snapshot LIMIT 2").fetchall()
    def response(status,**kw):
        r=Response(dict(status=status,symbol="XAUUSD_l",server_time=float(now),**kw))
        r["Cache-Control"]="no-store"
        return r
    if len(rows)!=1:return response("NO_TELEMETRY" if not rows else "MULTIPLE_SOURCES")
    received,a=rows[0]
    if a.get("symbol")!="XAUUSD_l" or a.get("server")!=BROKER:return response("SOURCE_MISMATCH")
    bid,ask,t=(a.get(k) for k in ("bid","ask","quote_time"))
    if not all(type(v) in (float,int) and isfinite(v) and v>0 for v in (bid,ask,t)) or ask<bid:return response("INVALID_QUOTE")
    age=float(now)-t
    if not a.get("connected") or not 0<=float(now)-received.timestamp()<=45 or not 0<=age<=30:return response("STALE_OR_DISCONNECTED")
    return response("LIVE",bid=bid,ask=ask,quote_time=t,received_at=received.timestamp(),quote_age_seconds=age)

# Separate display store: never insert provisional candles into market_bars.
import os,secrets
from psycopg.types.json import Jsonb
FRAMES={"M1":60,"M5":300,"M15":900,"H1":3600,"H4":14400}
SCHEMA="""CREATE TABLE IF NOT EXISTS live_chart_snapshot(id INTEGER PRIMARY KEY CHECK(id=1),received_at TIMESTAMPTZ NOT NULL,payload JSONB NOT NULL)"""
def price(v):return type(v) in (float,int) and isfinite(v) and v>0
@api_view(["POST","GET"])
def candles(request):
    if request.method=="POST":
        token=os.getenv("AMIR_COLLECTOR_TOKEN","")
        if not token or not secrets.compare_digest(token,request.headers.get("X-Collector-Token","")):return Response({"detail":"Unauthorized"},status=401)
        a=request.data
        if not isinstance(a,dict) or a.get("symbol")!="XAUUSD_l" or a.get("server")!=BROKER:return Response({"detail":"Source mismatch"},status=422)
        t=a.get("quote_time");bid=a.get("bid");ask=a.get("ask");bars=a.get("candles")
        if type(t)!=int or not price(bid) or not price(ask) or ask<bid or not isinstance(bars,dict) or not bars or not set(bars)<=set(FRAMES):return Response({"detail":"Invalid snapshot"},status=422)
        clean={}
        for tf,b in bars.items():
            if not isinstance(b,dict) or type(b.get("time"))!=int or not all(price(b.get(k)) for k in ("open","high","low","close")):return Response({"detail":"Invalid candle"},status=422)
            if not b["time"]<=t<b["time"]+FRAMES[tf] or not b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"]:return Response({"detail":"Invalid candle interval or OHLC"},status=422)
            clean[tf]={k:b[k] for k in ("time","open","high","low","close")}
        with connection() as conn:
            now=float(conn.execute("SELECT EXTRACT(EPOCH FROM clock_timestamp())").fetchone()[0])
            if not 0<=now-t<=30:return Response({"detail":"Stale or future quote"},status=422)
            conn.execute(SCHEMA)
            conn.execute("""INSERT INTO live_chart_snapshot VALUES(1,clock_timestamp(),%s)
                ON CONFLICT(id) DO UPDATE SET received_at=clock_timestamp(),payload=EXCLUDED.payload
                WHERE (live_chart_snapshot.payload->>'quote_time')::bigint<=%s""",(Jsonb(dict(quote_time=t,bid=bid,ask=ask,candles=clean)),t))
        return Response({"accepted":True})
    tf=request.query_params.get("timeframe","M15")
    if tf not in FRAMES:return Response({"detail":"Invalid timeframe"},status=422)
    with connection() as conn:
        now=float(conn.execute("SELECT EXTRACT(EPOCH FROM clock_timestamp())").fetchone()[0])
        row=conn.execute("SELECT received_at,payload FROM live_chart_snapshot WHERE id=1").fetchone() if conn.execute("SELECT to_regclass('live_chart_snapshot')").fetchone()[0] else None
        closed=conn.execute("""SELECT EXTRACT(EPOCH FROM b.time)::bigint,EXTRACT(EPOCH FROM min(e.received_at))::float8
            FROM market_bars b JOIN market_ingestion_events e ON e.symbol=b.symbol AND e.timeframe=b.timeframe AND e.candle_open=b.time
            WHERE b.symbol='XAUUSD_l' AND b.timeframe=%s AND b.source='ea_utc' AND e.source='ea_utc'
            AND b.time+%s*interval '1 second'<=to_timestamp(%s)
            AND e.received_at>=b.time+%s*interval '1 second' AND e.received_at<=to_timestamp(%s)
            GROUP BY b.time ORDER BY b.time DESC LIMIT 1""",(tf,FRAMES[tf],now,FRAMES[tf],now)).fetchone()
        issued=None
        if tf=="M15" and conn.execute("SELECT to_regclass('kalman_rl_forward_v1')").fetchone()[0]:
            issued=conn.execute("""SELECT EXTRACT(EPOCH FROM origin)::bigint,EXTRACT(EPOCH FROM max(issued_at))::float8
                FROM kalman_rl_forward_v1 GROUP BY origin ORDER BY origin DESC LIMIT 1""").fetchone()
    info=dict(server_time=now,closed_origin=closed[0]+FRAMES[tf] if closed else None,closed_receipt_delay=closed[1]-closed[0]-FRAMES[tf] if closed else None,
              forecast_origin=issued[0] if issued else None,forecast_issue_delay=issued[1]-issued[0] if issued else None)
    if row:
        a=row[1];b=a["candles"].get(tf)
        if 0<=now-a["quote_time"]<=30 and 0<=now-row[0].timestamp()<=10:
            if b and b["time"]<=now<b["time"]+FRAMES[tf]:
                return Response(dict(status="LIVE",symbol="XAUUSD_l",**info,bid=a["bid"],ask=a["ask"],quote_time=a["quote_time"],candle=b,candle_source="MT5_COPYRATES"))
    # Legacy telemetry fallback is read-only and has no exact forming candle.
    with connection() as conn:
        rows=conn.execute("SELECT received_at,payload FROM ea_snapshot LIMIT 2").fetchall()
    if len(rows)==1:
        received,a=rows[0]
        if a.get("symbol")=="XAUUSD_l" and a.get("server")==BROKER and a.get("connected") and all(price(a.get(k)) for k in ("bid","ask","quote_time")) and a["ask"]>=a["bid"] and 0<=now-a["quote_time"]<=30 and 0<=now-received.timestamp()<=45:
            return Response(dict(status="LIVE",symbol="XAUUSD_l",**info,bid=a["bid"],ask=a["ask"],quote_time=a["quote_time"],candle=None,candle_source="SAMPLED_BID"))
    return Response(dict(status="STALE_OR_NO_TELEMETRY",**info))
