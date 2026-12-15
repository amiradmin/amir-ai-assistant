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
