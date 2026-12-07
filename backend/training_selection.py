"""Snapshot selected ingestion events into a separate research dataset."""
import csv
import hashlib
import json
import uuid
from pathlib import Path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant import timescale_store as store

ROOT = Path("/app/artifacts/forex_predictor/research")
SOURCES = ("ea_utc", "ea_corrected_utc", "historical_csv")

@api_view(["POST"])
def prepare_training(request):
    ids = request.data.get("ids") if isinstance(request.data, dict) else None
    if not isinstance(ids, list) or not 1 <= len(ids) <= 25000 or any(type(i) is not int or not 0 < i < 2**63 for i in ids):
        return Response({"detail": "Select 1–25000 write events."}, status=400)
    ids = list(set(ids))
    with store.connection() as conn:
        rows = conn.execute("""SELECT DISTINCT b.time,b.open,b.high,b.low,b.close
            FROM market_ingestion_events e JOIN market_bars b
            ON (b.symbol,b.timeframe,b.time)=(e.symbol,e.timeframe,e.candle_open)
            WHERE e.id=ANY(%s) AND b.symbol='XAUUSD_l' AND b.timeframe='M1'
            AND b.source=ANY(%s) AND b.time <= now()-interval '1 minute'
            ORDER BY b.time""", (ids,list(SOURCES))).fetchall()
    if not rows:
        return Response({"detail":"Selection contains no eligible closed M1 candles."}, status=422)
    job = uuid.uuid4().hex
    directory = ROOT / job
    directory.mkdir(parents=True, exist_ok=False)
    path = directory / "selection.csv"
    with path.open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["time","open","high","low","close"])
        writer.writerows((row[0].isoformat(),*row[1:]) for row in rows)
    manifest = {"job":job,"selected_events":len(ids),"eligible_candles":len(rows),
        "excluded_or_duplicate_events":len(ids)-len(rows),"start":rows[0][0].isoformat(),
        "end":rows[-1][0].isoformat(),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
        "minimum_rows":3000,"ready":len(rows)>=3000}
    (directory/"selection.json").write_text(json.dumps(manifest))
    return Response(manifest)
