import json,logging,os
from datetime import datetime,timezone,timedelta
from urllib.error import HTTPError
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.sentiment import headlines,analyze,analyze_openai

INTERVAL=timedelta(minutes=5)

def schedule(attempt, now, provider='gemini'):
    due=attempt+INTERVAL if attempt else now
    return {"next_analysis_at":due.isoformat(),"interval_seconds":300,
            "server_time":now.isoformat(),
            "auto_enabled":provider=="gemini" and os.getenv("SENTIMENT_AUTO_ENABLED","0")=="1",
            "configured":bool(os.getenv("GEMINI_API_KEY" if provider=="gemini" else "OPENAI_API_KEY"))}

@api_view(["GET","POST"])
def sentiment(request, provider="gemini"):
    if provider not in ("gemini","openai"):
        return Response({"reason":"UNKNOWN_PROVIDER"},status=404)
    history="sentiment_history" if provider=="gemini" else "openai_sentiment_history"
    attempts="sentiment_attempt" if provider=="gemini" else "openai_sentiment_attempt"
    lock_id=847123 if provider=="gemini" else 847124
    if request.method=="POST" and request.content_type!="application/json":
        return Response({"reason":"JSON_REQUIRED"},status=415)
    timing={}
    try:
        with connection() as conn:
            now=datetime.now(timezone.utc)
            if request.method=="POST":
                # Session lock survives the cooldown commit and covers external calls.
                if not conn.execute("SELECT pg_try_advisory_lock(%s)",(lock_id,)).fetchone()[0]:
                    return Response({"reason":"ANALYSIS_RUNNING"},status=409)
            row=conn.execute(f"SELECT created_at,payload FROM {history} ORDER BY created_at DESC LIMIT 1").fetchone()
            attempt=conn.execute(f"SELECT attempted_at FROM {attempts} WHERE id=1").fetchone()
            last=attempt[0] if attempt else None
            timing=schedule(last,now,provider)
            if request.method=="GET":
                if row:
                    return Response(dict(row[1],created_at=row[0].isoformat(),cached=True,stale=now-row[0]>timedelta(hours=2),**timing))
                return Response({"reason":"NO_ANALYSIS",**timing})
            if not timing["configured"]:
                return Response({"reason":"PROVIDER_NOT_CONFIGURED",**timing},status=503)
            if last and now-last<INTERVAL:
                return Response({"reason":"COOLDOWN_5_MIN",**timing},status=429)
            conn.execute(f"INSERT INTO {attempts}(id,attempted_at) VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET attempted_at=EXCLUDED.attempted_at",(now,))
            conn.commit()
            timing=schedule(now,datetime.now(timezone.utc),provider)
            items=headlines()
            if not items:return Response({"reason":"NO_RECENT_HEADLINES",**timing},status=503)
            data=(analyze if provider=="gemini" else analyze_openai)(items)
            finished=datetime.now(timezone.utc)
            conn.execute(f"INSERT INTO {history}(created_at,payload) VALUES(%s,%s::jsonb)",(finished,json.dumps(data)))
            return Response(dict(data,created_at=finished.isoformat(),cached=False,stale=False,**schedule(now,finished,provider)))
    except HTTPError as exc:
        return Response({"reason":"UPSTREAM_HTTP_"+str(exc.code),**timing},status=503)
    except Exception as exc:
        logging.getLogger(__name__).warning("Sentiment %s unavailable: %s",provider,type(exc).__name__)
        return Response({"reason":"SENTIMENT_UNAVAILABLE",**timing},status=503)
