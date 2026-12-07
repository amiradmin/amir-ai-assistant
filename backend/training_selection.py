"""Immutable research snapshots from selected or historical closed M1 bars."""
import csv
import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant import timescale_store as store

ROOT = Path("/app/artifacts/forex_predictor/research")
SOURCES = ("ea_utc", "ea_corrected_utc", "historical_csv")

@api_view(["POST"])
def prepare_training(request):
    if not isinstance(request.data, dict):
        return Response({"detail":"Expected an object"},status=400)
    d=request.data
    mode=d.get("source","selected")
    if mode not in ("selected","historical","combined"):
        return Response({"detail":"Invalid data source"},status=400)
    ids=d.get("ids",[])
    if not isinstance(ids,list) or len(ids)>25000 or any(type(i) is not int or not 0<i<2**63 for i in ids):
        return Response({"detail":"Invalid event IDs"},status=400)
    ids=list(set(ids))
    parent=d.get("selection")
    selected={}
    parent_events=0
    if parent and mode!="historical":
        import re
        if not isinstance(parent,str) or not re.fullmatch(r"[a-f0-9]{32}",parent):
            return Response({"detail":"Invalid selection"},status=400)
        p=ROOT/parent/"selection.csv"
        if not p.is_file():
            return Response({"detail":"Selection not found"},status=404)
        manifest=json.loads((p.parent/"selection.json").read_text())
        parent_events=manifest.get("selected_events",0)
        if hashlib.sha256(p.read_bytes()).hexdigest()!=manifest["sha256"]:
            return Response({"detail":"Selection checksum mismatch"},status=409)
        with p.open() as f:
            for row in csv.DictReader(f):
                t=datetime.fromisoformat(row["time"])
                selected[t]=(t,*[float(row[k]) for k in ("open","high","low","close")])
    try:
        limit=int(d.get("limit",60000))
        if not 3000<=limit<=120000: raise ValueError()
        def parse(v):
            if not v: return None
            t=datetime.fromisoformat(v)
            return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)
        start,end=parse(d.get("start")),parse(d.get("end"))
        if start and end and start>=end: raise ValueError()
    except (ValueError,TypeError):
        return Response({"detail":"Invalid UTC range or row limit (3000–120000)"},status=400)
    with store.connection() as conn:
        if ids and mode!="historical":
            rows=conn.execute("""SELECT DISTINCT b.time,b.open,b.high,b.low,b.close
                FROM market_ingestion_events e JOIN market_bars b
                ON (b.symbol,b.timeframe,b.time)=(e.symbol,e.timeframe,e.candle_open)
                WHERE e.id=ANY(%s) AND b.symbol='XAUUSD_l' AND b.timeframe='M1'
                AND b.source=ANY(%s) AND b.time<=now()-interval '1 minute'""",(ids,list(SOURCES))).fetchall()
            selected.update((row[0],row) for row in rows)
        historical=[]
        if mode!="selected":
            historical=conn.execute("""SELECT time,open,high,low,close FROM market_bars
                WHERE symbol='XAUUSD_l' AND timeframe='M1' AND source=ANY(%s)
                AND time<=now()-interval '1 minute'
                AND (%s::timestamptz IS NULL OR time >= %s)
                AND (%s::timestamptz IS NULL OR time < %s)
                ORDER BY time DESC LIMIT %s""",(list(SOURCES),start,start,end,end,limit)).fetchall()
    if mode=="combined" and not selected:
        return Response({"detail":"Choose selected candles first"},status=422)
    merged={row[0]:row for row in historical}
    merged.update(selected)
    rows=sorted(merged.values())
    if not rows or len(rows)>120000:
        return Response({"detail":"No eligible candles or combined dataset exceeds 120000 rows"},status=422)
    job=uuid.uuid4().hex
    directory=ROOT/job
    directory.mkdir(parents=True,exist_ok=False)
    path=directory/"selection.csv"
    with path.open("w",newline="") as out:
        writer=csv.writer(out)
        writer.writerow(["time","open","high","low","close"])
        writer.writerows((row[0].isoformat(),*row[1:]) for row in rows)
    manifest={"job":job,"source":mode,"selected_events":len(ids)+parent_events,
        "selected_candles":len(selected),"historical_candles":len(historical),"eligible_candles":len(rows),
        "excluded_or_duplicate_events":max(0,len(ids)-len(selected)),"start":rows[0][0].isoformat(),
        "end":rows[-1][0].isoformat(),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
        "minimum_rows":3000,"ready":len(rows)>=3000}
    (directory/"selection.json").write_text(json.dumps(manifest))
    return Response(manifest)
