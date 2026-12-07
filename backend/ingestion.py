from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant import timescale_store as store



@api_view(["GET"])
def live_ingestion(request):
    try:
        minutes = int(request.query_params.get("minutes", "5"))
        before = int(request.query_params.get("before", "0"))
        if before < 0 or before > 9223372036854775807:
            raise ValueError()
        if minutes not in (1, 4, 5, 15, 30, 60):
            raise ValueError()
    except ValueError:
        return Response({"detail": "Invalid window"}, status=422)
    symbol = request.query_params.get("symbol", "XAUUSD_l")
    try:
        store.validate_request(symbol, "M1", 1)
    except ValueError:
        return Response({"detail": "Invalid symbol"}, status=422)
    with store.connection() as conn:
        now, started = conn.execute("SELECT now(), started_at FROM market_ingestion_start WHERE id=1").fetchone()
        rows = conn.execute("""SELECT timeframe, count(*) FILTER (WHERE operation='INSERT'),
            count(*) FILTER (WHERE operation='UPDATE'), max(received_at)
            FROM market_ingestion_events WHERE symbol=%s AND received_at > %s - %s * interval '1 minute'
            AND received_at <= %s GROUP BY timeframe""", (symbol, now, minutes, now)).fetchall()
        totals = conn.execute("""SELECT timeframe, count(*) FILTER (WHERE operation='INSERT'),
            count(*) FILTER (WHERE operation='UPDATE') FROM market_ingestion_events
            WHERE symbol=%s GROUP BY timeframe""", (symbol,)).fetchall()
        events = conn.execute("""SELECT id,received_at,timeframe,candle_open,operation,source
            FROM market_ingestion_events WHERE symbol=%s AND (%s=0 OR id<%s)
            ORDER BY id DESC LIMIT 201""", (symbol, before, before)).fetchall()
        latest = conn.execute("""SELECT DISTINCT ON (timeframe) timeframe, received_at, id
            FROM market_ingestion_events WHERE symbol=%s ORDER BY timeframe, id DESC""", (symbol,)).fetchall()
    next_before = str(events[199][0]) if len(events)>200 else None
    events = events[:200]
    counts = {tf: {"inserted": 0, "updated": 0, "last_write": None} for tf in store.TIMEFRAMES}
    for tf, inserted, updated, last in rows:
        counts[tf] = dict(inserted=inserted, updated=updated, last_write=last)
    for row in counts.values():
        row.update(total_inserted=0, total_updated=0)
    for tf, inserted, updated in totals:
        if tf in counts:
            counts[tf].update(total_inserted=inserted, total_updated=updated)
    for tf, last, event_id in latest:
        if tf in counts:
            counts[tf]["latest_write"] = last
            counts[tf]["latest_id"] = str(event_id)
    return Response({"next_before": next_before, "page_size": 200, "as_of": now, "tracking_since": started, "minutes": minutes, "symbol": symbol,
        "counts": counts, "events": [dict(zip(("id","received_at","timeframe","candle_open","operation","source"), row)) for row in events]})
