import json,logging
from datetime import datetime,timezone,timedelta
from urllib.error import HTTPError
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.sentiment import headlines,analyze

@api_view(["GET","POST"])
def sentiment(request):
    if request.method=="POST" and request.content_type!="application/json":
        return Response({"reason":"JSON_REQUIRED"},status=415)
    stage="database"
    try:
        with connection() as conn:
            if request.method=="POST":
                if not conn.execute("SELECT pg_try_advisory_xact_lock(847123)").fetchone()[0]:
                    return Response({"reason":"ANALYSIS_RUNNING"},status=409)
            row=conn.execute("SELECT created_at,payload FROM sentiment_history ORDER BY created_at DESC LIMIT 1").fetchone()
            now=datetime.now(timezone.utc)
            if row and (request.method=="GET" or now-row[0]<timedelta(minutes=30)):
                return Response(dict(row[1],created_at=row[0].isoformat(),cached=True,stale=now-row[0]>timedelta(hours=2)))
            if request.method=="GET":
                return Response({"reason":"NO_ANALYSIS"})
            attempt=conn.execute("SELECT attempted_at FROM sentiment_attempt WHERE id=1").fetchone()
            if attempt and now-attempt[0]<timedelta(minutes=30):
                return Response({"reason":"COOLDOWN_30_MIN"},status=429)
            conn.execute("INSERT INTO sentiment_attempt(id,attempted_at) VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET attempted_at=EXCLUDED.attempted_at",(now,))
            # Commit cooldown before external requests, including failed requests.
            conn.commit()
        stage="news_feed"
        items=headlines()
        if not items:return Response({"reason":"NO_RECENT_HEADLINES"},status=503)
        stage="gemini_model"
        data=analyze(items)
        stage="save_result"
        now=datetime.now(timezone.utc)
        with connection() as conn:
            conn.execute("INSERT INTO sentiment_history(created_at,payload) VALUES(%s,%s::jsonb)",(now,json.dumps(data)))
        return Response(dict(data,created_at=now.isoformat(),cached=False,stale=False))
    except HTTPError as exc:
        logging.getLogger(__name__).warning("Sentiment %s upstream HTTP %s",stage,exc.code)
        return Response({"reason":"UPSTREAM_HTTP_"+str(exc.code),"stage":stage},status=503)
    except TimeoutError:
        logging.getLogger(__name__).warning("Sentiment %s timed out",stage)
        return Response({"reason":"UPSTREAM_TIMEOUT","stage":stage},status=503)
    except Exception as exc:
        logging.getLogger(__name__).warning("Sentiment %s unavailable: %s",stage,type(exc).__name__)
        return Response({"reason":"SENTIMENT_UNAVAILABLE","stage":stage},status=503)
