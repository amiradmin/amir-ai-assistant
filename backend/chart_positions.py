"""Read-only MT5 position overlay; no execution or inferred fills."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.data_repair.offset_registry import BROKER

@api_view(["GET"])
def positions(request):
    with connection() as conn:
        now=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        rows=conn.execute("SELECT received_at,payload FROM ea_snapshot LIMIT 2").fetchall()
    def result(status,**kw):
        r=Response(dict(status=status,positions=[],**kw) if "positions" not in kw else dict(status=status,**kw))
        r["Cache-Control"]="no-store"
        return r
    if len(rows)!=1:return result("NO_TELEMETRY" if not rows else "MULTIPLE_ACCOUNTS")
    received,a=rows[0]
    age=(now-received).total_seconds()
    if a.get("server")!=BROKER:return result("SOURCE_MISMATCH")
    if not a.get("connected") or not 0<=age<=45:return result("STALE_OR_DISCONNECTED",age_seconds=age)
    # Broker-reported floating P&L is in account currency, not calculated USD.
    fields=("ticket","side","volume","entry","sl","tp","profit","opened_at")
    return result("CONNECTED",positions=[{k:p.get(k) for k in fields} for p in a.get("positions",[]) if p.get("symbol")=="XAUUSD_l"],
                  currency=a.get("currency"),mode=a.get("mode"),age_seconds=age,received_at=received.isoformat())
