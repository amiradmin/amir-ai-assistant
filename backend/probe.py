import os,secrets,math
from datetime import datetime,timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework import serializers
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection

class Bar(serializers.Serializer):
    timeframe=serializers.ChoiceField(choices=["M1","M5","M15","H1","H4"])
    server_time=serializers.IntegerField(min_value=1,max_value=253402300799)
    open=serializers.FloatField()
    high=serializers.FloatField()
    low=serializers.FloatField()
    close=serializers.FloatField()
    def validate(self,a):
        if not all(math.isfinite(a[k]) and a[k]>0 for k in ("open","high","low","close")) or not a["low"]<=min(a["open"],a["close"])<=max(a["open"],a["close"])<=a["high"]:
            raise serializers.ValidationError("Invalid OHLC")
        return a

class Session(serializers.Serializer):
    day=serializers.IntegerField(min_value=0,max_value=6)
    from_=serializers.IntegerField(source="from",min_value=0,max_value=172800)
    to=serializers.IntegerField(min_value=0,max_value=172800)

class Probe(serializers.Serializer):
    symbol=serializers.ChoiceField(choices=["XAUUSD_l"])
    server=serializers.CharField(max_length=128)
    currency=serializers.CharField(max_length=16)
    offset_minutes=serializers.ChoiceField(choices=[120,180])
    contract_size=serializers.FloatField(min_value=0)
    tick_size=serializers.FloatField(min_value=0)
    tick_value_loss=serializers.FloatField(min_value=0)
    volume_min=serializers.FloatField(min_value=0)
    volume_max=serializers.FloatField(min_value=0)
    volume_step=serializers.FloatField(min_value=0)
    point=serializers.FloatField(min_value=0)
    stops_level=serializers.IntegerField(min_value=0)
    sessions=serializers.ListField(child=serializers.DictField(),max_length=224)
    bars=Bar(many=True,max_length=600)
    def validate(self,a):
        if not all(math.isfinite(v) for v in a.values() if isinstance(v,float)):
            raise serializers.ValidationError("Invalid specification")
        for s in a["sessions"]:
            if set(s)!={"day","from","to"} or any(type(v)!=int for v in s.values()) or not 0<=s["day"]<=6 or not 0<=s["from"]<=172800 or not 0<=s["to"]<=172800:
                raise serializers.ValidationError("Invalid session")
        return a

def compare(bars,lookup):
    out={}
    for offset in (120,180):
        counts={}
        for b in bars:
            tf=b["timeframe"]
            c=counts.setdefault(tf,{"submitted":0,"overlap":0,"matched":0})
            c["submitted"]+=1
            old=lookup.get((tf,b["server_time"]-offset*60))
            if old:
                c["overlap"]+=1
                c["matched"]+=int(all(abs(b[k]-old[k])<=0.011 for k in ("open","high","low","close")))
        out[str(offset)]=counts
    return out

@api_view(["POST"])
def probe(request):
    token=os.getenv("AMIR_COLLECTOR_TOKEN","")
    if not token or not secrets.compare_digest(token,request.headers.get("X-Collector-Token","")):
        return Response({"detail":"Unauthorized"},status=401)
    s=Probe(data=request.data)
    if not s.is_valid():return Response({"detail":s.errors},status=422)
    a=dict(s.validated_data)
    with connection() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS ea_market_probe (id integer PRIMARY KEY CHECK(id=1), received_at timestamptz NOT NULL, payload jsonb NOT NULL)")
        conn.execute("INSERT INTO ea_market_probe VALUES(1,now(),%s) ON CONFLICT(id) DO UPDATE SET received_at=now(),payload=EXCLUDED.payload",(Jsonb(a),))
    return Response({"accepted":True,"quarantined":True,"execution_enabled":False})

@api_view(["GET"])
def probe_status(request):
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('ea_market_probe')").fetchone()[0]:
            return Response({"status":"NO_PROBE"})
        row=conn.execute("SELECT received_at,payload FROM ea_market_probe WHERE id=1").fetchone()
        if not row:return Response({"status":"NO_PROBE"})
        a=dict(row[1]);bars=a.pop("bars")
        lookup={}
        for tf in {b["timeframe"] for b in bars}:
            times=[datetime.fromtimestamp(b["server_time"]-o*60,timezone.utc) for b in bars if b["timeframe"]==tf for o in (120,180)]
            rows=conn.execute("SELECT EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close FROM market_bars WHERE symbol=%s AND timeframe=%s AND time=ANY(%s) AND source='historical_csv'",(a["symbol"],tf,times)).fetchall()
            lookup.update({(tf,r[0]):dict(zip(("open","high","low","close"),r[1:])) for r in rows})
    return Response({"status":"QUARANTINED","received_at":row[0].isoformat(),"specification":a,"offset_comparison":compare(bars,lookup),"execution_enabled":False,"ingestion_enabled":False})
