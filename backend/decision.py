from datetime import datetime,timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection,fetch_bars
from assistant.decision import evaluate

@api_view(["GET"])
def decision(request):
    with connection() as conn:
        frames={tf:fetch_bars(conn,"XAUUSD_l",tf,60) for tf in ("H1","M15","M5")}
        rows=conn.execute("SELECT received_at,payload FROM ea_snapshot ORDER BY received_at DESC LIMIT 2").fetchall()
        account=dict(rows[0][1],received_at=rows[0][0].timestamp()) if len(rows)==1 else None
        row=conn.execute("SELECT created_at,payload FROM gemini_skill_reports ORDER BY created_at DESC LIMIT 1").fetchone()
    news=None
    if row:
        f=row[1].get("evidence",{}).get("fundamental",{})
        news={"status":"CONTEXT_ONLY","score":f.get("score"),"report_at":row[0].isoformat(),"headline_at":f.get("created_at"),"analysis":row[1].get("analysis",{}).get("fundamental")}
    return Response(evaluate(frames,account,datetime.now(timezone.utc).timestamp(),news))
