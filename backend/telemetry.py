import os,secrets,math
from datetime import datetime,timezone
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response
from psycopg.types.json import Jsonb
from assistant.timescale_store import connection

class Position(serializers.Serializer):
    ticket=serializers.RegexField(r"^[0-9]{1,20}$")
    symbol=serializers.RegexField(r"^[A-Za-z0-9_.-]{1,32}$")
    side=serializers.ChoiceField(choices=["BUY","SELL"])
    volume=serializers.FloatField(min_value=0)
    entry=serializers.FloatField(min_value=0)
    sl=serializers.FloatField(min_value=0)
    tp=serializers.FloatField(min_value=0)
    profit=serializers.FloatField()

class Snapshot(serializers.Serializer):
    account=serializers.RegexField(r"^[0-9]{1,20}$")
    server=serializers.CharField(max_length=128)
    currency=serializers.CharField(max_length=16)
    mode=serializers.ChoiceField(choices=["DEMO","REAL","CONTEST"])
    symbol=serializers.RegexField(r"^[A-Za-z0-9_.-]{1,32}$")
    balance=serializers.FloatField()
    equity=serializers.FloatField()
    margin=serializers.FloatField()
    free_margin=serializers.FloatField()
    profit=serializers.FloatField()
    bid=serializers.FloatField(min_value=0)
    ask=serializers.FloatField(min_value=0)
    quote_time=serializers.IntegerField(min_value=0,max_value=253402300799)
    connected=serializers.BooleanField()
    positions=Position(many=True,max_length=500)
    def validate(self,a):
        values=[v for v in a.values() if isinstance(v,float)]
        values += [v for p in a["positions"] for v in p.values() if isinstance(v,float)]
        if not all(math.isfinite(v) for v in values) or a["ask"]<a["bid"]:
            raise serializers.ValidationError("Invalid numeric data")
        return a

@api_view(["POST"])
def telemetry(request):
    token=os.getenv("AMIR_COLLECTOR_TOKEN","")
    if not token or not secrets.compare_digest(token,request.headers.get("X-Collector-Token","")):
        return Response({"detail":"Unauthorized"},status=401)
    s=Snapshot(data=request.data)
    if not s.is_valid():return Response({"detail":s.errors},status=422)
    a=dict(s.validated_data)
    with connection() as conn:
        conn.execute("""INSERT INTO ea_snapshot(account,server,received_at,payload)
            VALUES (%s,%s,now(),%s) ON CONFLICT(account,server)
            DO UPDATE SET received_at=now(),payload=EXCLUDED.payload""",(a["account"],a["server"],Jsonb(a)))
    return Response({"accepted":True,"execution_enabled":False})

@api_view(["GET"])
def account(request):
    with connection() as conn:
        rows=conn.execute("SELECT received_at,payload FROM ea_snapshot ORDER BY received_at DESC LIMIT 2").fetchall()
    if not rows:return Response({"status":"NO_EA","execution_enabled":False})
    now=datetime.now(timezone.utc)
    # A previous login remains in the table; only concurrent fresh accounts are ambiguous.
    active=[(received,a) for received,a in rows if 0<=(now-received).total_seconds()<=45 and a["connected"]]
    if len(active)>1:
        return Response({"status":"MULTIPLE_ACCOUNTS","execution_enabled":False})
    received,a=active[0] if active else rows[0]
    age=max(0,(now-received).total_seconds())
    quote_age=now.timestamp()-a["quote_time"]
    return Response({"status":"CONNECTED" if age<=45 and a["connected"] else "STALE",
        "received_at":received.isoformat(),"quote_fresh":0<=quote_age<=30 and age<=45 and a["connected"],
        "execution_enabled":False,"snapshot":a})
