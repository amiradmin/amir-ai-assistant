"""V17 local manual journal. Records only; never invokes execution."""
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from uuid import UUID
from psycopg.types.json import Jsonb
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from assistant.timescale_store import connection

SCHEMA="""CREATE TABLE IF NOT EXISTS trading_journal_v1(
 id UUID PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
 opened_at TIMESTAMPTZ NOT NULL, closed_at TIMESTAMPTZ,
 payload JSONB NOT NULL, ai_context JSONB NOT NULL, closing JSONB,
 CHECK(closed_at IS NULL OR closed_at>=opened_at),
 CHECK((closed_at IS NULL)=(closing IS NULL))
);"""
STRATEGIES=("pullback","breakout","support","resistance","range","compression","other")
FRAMES=("M1","M5","M15","H1","H4")
def number(data,key,zero=False,signed=False):
    try:v=Decimal(str(data[key]))
    except (KeyError,InvalidOperation,ValueError,TypeError):raise ValueError("Invalid "+key)
    if not v.is_finite() or abs(v)>Decimal("1000000000") or (not signed and (v<0 or (not zero and v==0))):raise ValueError("Invalid "+key)
    return v.quantize(Decimal("0.00000001"))
def positive(data,key):
    v=number(data,key)
    if v<=0:raise ValueError("Invalid "+key)
    return v
def date(data,key,now):
    try:v=datetime.fromisoformat(str(data[key]).replace("Z","+00:00"))
    except (KeyError,ValueError,TypeError):raise ValueError("Invalid "+key)
    if v.tzinfo is None or v>now:raise ValueError(key+" must be a nonfuture timezone-aware timestamp")
    return v.astimezone(timezone.utc)
def note(data,key):
    v=data.get(key,"")
    if not isinstance(v,str) or len(v)>4000:raise ValueError("Invalid "+key)
    return v
def context(conn,now,opened):
    # Server-side recorded context at logging, not reconstructed historical advice.
    result={"captured_at":now.isoformat(),"scope":"AT_LOGGING_NOT_AT_ENTRY","v16":None,"v12":None}
    for table in ("strategy_adaptive_v1","kalman_online_v12_setup"):
        if not conn.execute("SELECT to_regclass(%s)",(table,)).fetchone()[0]:continue
        if table=="strategy_adaptive_v1":
            row=conn.execute("""SELECT origin,issued_at,entry_at,decision FROM strategy_adaptive_v1
                WHERE version='v16-r1' AND source_version='v15-r1' AND issued_at<=%s AND entry_at>%s
                ORDER BY origin DESC LIMIT 1""",(now,now)).fetchone()
            if row:
                d=row[3];result["v16"]=dict(origin=row[0].isoformat(),issued_at=row[1].isoformat(),side=d.get("side"),strategy=d.get("strategy"),reason=d.get("reason"),issued_before_entry=row[1]<=opened)
        else:
            row=conn.execute("""SELECT origin,issued_at,entry_at,setup,artifact_id FROM kalman_online_v12_setup
                WHERE cohort='CORE' AND issued_at<=%s AND entry_at>%s ORDER BY origin DESC LIMIT 1""",(now,now)).fetchone()
            if row:
                d=row[3];result["v12"]=dict(origin=row[0].isoformat(),issued_at=row[1].isoformat(),action=d.get("action"),artifact_id=row[4],issued_before_entry=row[1]<=opened)
    return result
def item(r):
    return dict(id=str(r[0]),created_at=r[1].isoformat(),opened_at=r[2].isoformat(),
        closed_at=r[3].isoformat() if r[3] else None,trade=r[4],ai_context=r[5],closing=r[6])
FIELDS="id,created_at,opened_at,closed_at,payload,ai_context,closing"
def opening(data):
    side=data.get("side");frame=data.get("timeframe");strategy=data.get("strategy");mode=data.get("mode")
    if side not in ("BUY","SELL") or frame not in FRAMES or strategy not in STRATEGIES or mode not in ("REAL","DEMO","PAPER"):raise ValueError("Invalid direction, timeframe, strategy or account mode")
    e,sl,tp,lots,contract=[positive(data,k) for k in ("entry","stop","target","lots","contract")]
    if not (sl<e<tp if side=="BUY" else tp<e<sl):raise ValueError("Stop and target must be on the correct sides of entry")
    return dict(symbol="XAUUSD_l",side=side,timeframe=frame,strategy=strategy,mode=mode,
        entry=str(e),stop=str(sl),target=str(tp),lots=str(lots),contract=str(contract),
        planned_risk_usd=str(abs(e-sl)*lots*contract),notes=note(data,"notes"))
def closing(data,trade):
    exit=positive(data,"exit");fees=number(data,"fees_usd",zero=True,signed=True)
    entry=Decimal(trade["entry"]);volume=Decimal(trade["lots"])*Decimal(trade["contract"])
    gross=(exit-entry)*volume*(1 if trade["side"]=="BUY" else -1)
    net=gross-fees
    risk=Decimal(trade["planned_risk_usd"])
    return dict(exit=str(exit),fees_usd=str(fees),gross_usd=str(gross),net_usd=str(net),
        r_multiple=str(net/risk),notes=note(data,"notes"))
def stats(rows):
    groups={}
    for r in rows:
        t=r[4];c=r[6]
        if not c:continue
        for kind,key in (("mode",t["mode"]),("strategy",t["mode"]+"/"+t["strategy"]),("timeframe",t["mode"]+"/"+t["timeframe"])):
            groups.setdefault(kind,{}).setdefault(key,[]).append(Decimal(c["net_usd"]))
    def summary(values):
        n=len(values)
        return dict(n=n,net_usd=float(sum(values)),win_rate=sum(v>0 for v in values)/n,
            expectancy_usd=float(sum(values)/n))
    return {k:{name:summary(v) for name,v in group.items()} for k,group in groups.items()}
def local_write(request):
    # Local single-user deployment only. Reject cross-site browser writes.
    if request.headers.get("Sec-Fetch-Site") not in (None,"same-origin","none"):return False
    origin=request.headers.get("Origin")
    return origin in (None,"http://localhost:5175","http://127.0.0.1:5175","http://localhost:8030","http://127.0.0.1:8030")
@api_view(["GET","POST"])
@parser_classes([JSONParser])
def journal(request):
    if request.method=="POST" and not local_write(request):return Response({"detail":"Local same-origin access required"},status=403)
    with connection() as conn:
        if request.method=="GET":
            rows=conn.execute("SELECT "+FIELDS+" FROM trading_journal_v1 ORDER BY created_at DESC LIMIT 1000").fetchall()
            return Response(dict(status="OK",trades=[item(r) for r in rows],groups=stats(rows),limit=1000))
        data=request.data
        try:
            if not isinstance(data,dict):raise ValueError("Expected object")
            key=UUID(str(data.get("id","")))
            now=conn.execute("SELECT clock_timestamp()").fetchone()[0]
            opened=date(data,"opened_at",now);payload=opening(data)
        except (ValueError,InvalidOperation):return Response({"detail":"Invalid journal record; check all fields"},status=422)
        ai=context(conn,now,opened)
        row=conn.execute("""INSERT INTO trading_journal_v1(id,opened_at,payload,ai_context)
            VALUES(%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING RETURNING """+FIELDS,(key,opened,Jsonb(payload),Jsonb(ai))).fetchone()
        if row:return Response(item(row),status=201)
        row=conn.execute("SELECT "+FIELDS+" FROM trading_journal_v1 WHERE id=%s",(key,)).fetchone()
        if row and row[2]==opened and row[4]==payload:return Response(item(row))
        return Response({"detail":"Journal ID conflict"},status=409)
@api_view(["POST"])
@parser_classes([JSONParser])
def close(request,trade_id):
    if not local_write(request):return Response({"detail":"Local same-origin access required"},status=403)
    with connection() as conn:
        row=conn.execute("SELECT "+FIELDS+" FROM trading_journal_v1 WHERE id=%s FOR UPDATE",(trade_id,)).fetchone()
        if not row:return Response({"detail":"Trade not found"},status=404)
        try:
            if not isinstance(request.data,dict):raise ValueError("Expected object")
            now=conn.execute("SELECT clock_timestamp()").fetchone()[0]
            closed=date(request.data,"closed_at",now)
            if closed<row[2]:raise ValueError("Exit before entry")
            payload=closing(request.data,row[4])
        except (ValueError,InvalidOperation):return Response({"detail":"Invalid exit record"},status=422)
        if row[3]:
            if row[3]==closed and row[6]==payload:return Response(item(row))
            return Response({"detail":"Trade already closed"},status=409)
        saved=conn.execute("UPDATE trading_journal_v1 SET closed_at=%s,closing=%s WHERE id=%s RETURNING "+FIELDS,(closed,Jsonb(payload),trade_id)).fetchone()
        return Response(item(saved))
