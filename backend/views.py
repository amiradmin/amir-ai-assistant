import math, os, secrets
from datetime import datetime, timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response
from psycopg.rows import dict_row
from assistant import timescale_store as store
from assistant.live_ingest import verified_live_bars
from .recovery_clock import clock_state

class BarSerializer(serializers.Serializer):
    symbol = serializers.RegexField(r"^[A-Za-z0-9_.-]{1,32}$")
    timeframe = serializers.ChoiceField(choices=store.TIMEFRAMES)
    time = serializers.IntegerField(min_value=1,max_value=253402300799)
    open = serializers.FloatField()
    high = serializers.FloatField()
    low = serializers.FloatField()
    close = serializers.FloatField()
    tick_volume = serializers.IntegerField(min_value=0,max_value=2**63-1)
    spread = serializers.IntegerField(min_value=0,max_value=2**31-1)
    def validate(self,a):
        if not all(math.isfinite(a[k]) and a[k]>0 for k in ("open","high","low","close")) or a["high"]<max(a["open"],a["close"],a["low"]) or a["low"]>min(a["open"],a["close"]):
            raise serializers.ValidationError("Invalid OHLC")
        return a

@api_view(["POST"])
def ingest(request):
    token=os.getenv("AMIR_COLLECTOR_TOKEN","")
    if not token or not secrets.compare_digest(token,request.headers.get("X-Collector-Token","")):
        return Response({"detail":"Unauthorized"},status=401)
    if not isinstance(request.data,list) or not 1<=len(request.data)<=1000:
        return Response({"detail":"Batch must contain 1-1000 bars"},status=422)
    s=BarSerializer(data=request.data,many=True)
    if not s.is_valid():
        return Response({"detail":s.errors},status=422)
    try:
        offset=int(request.headers.get("X-Server-Utc-Offset-Minutes",""))
    except ValueError:
        offset=None
    with store.connection() as conn:
        conn.row_factory = dict_row
        if not verified_live_bars(s.validated_data,offset,clock_state(conn),datetime.now(timezone.utc)):
            return Response({"detail":"Waiting for verified broker UTC clock or recent closed bars"},status=503)
        count=store.upsert_bars(conn,s.validated_data)
    return Response({"accepted":count})

@api_view(["GET"])
def market(request):
    symbol=request.query_params.get("symbol","XAUUSD_l")
    timeframe=request.query_params.get("timeframe","M15")
    try:
        limit=int(request.query_params.get("limit","180"))
        store.validate_request(symbol,timeframe,limit)
    except ValueError as exc:
        return Response({"detail":str(exc)},status=422)
    with store.connection() as conn:
        bars=store.fetch_bars(conn,symbol,timeframe,limit)
    return Response({"symbol":symbol,"timeframe":timeframe,"source":"STORED_CLOSED_BARS","bars":bars})

@api_view(["GET"])
def health(request):
    try:
        with store.connection() as conn:
            conn.execute("SELECT 1 FROM market_bars LIMIT 1")
    except Exception:
        return Response({"detail":"Database unavailable"},status=503)
    return Response({"status":"ok","database":"timescaledb","order_execution":False})
