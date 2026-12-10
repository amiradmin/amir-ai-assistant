import json,logging,os,time
from datetime import datetime,timezone,timedelta
from urllib.error import HTTPError
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.openrouter_client import ResponseError
from assistant import cloudflare_client
from assistant.sentiment import headlines,analyze,analyze_groq,analyze_openrouter,analyze_cloudflare

INTERVAL=timedelta(minutes=5)
HEADLINE_LOCKS = {"gemini": 847123, "groq": 847125, "openrouter": 847127, "cloudflare": 847129}


def headline_attempt_table(provider):
    return "sentiment_attempt" if provider == "gemini" else f"{provider}_sentiment_attempt"


def write_headline_status(conn, provider, attempted_at, state, stage, **fields):
    payload = {
        "state": state, "stage": stage, "attempted_at": attempted_at.isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(), **fields,
    }
    conn.execute(
        "INSERT INTO sentiment_provider_status(provider,payload) VALUES(%s,%s::jsonb) "
        "ON CONFLICT(provider) DO UPDATE SET payload=EXCLUDED.payload",
        (provider, json.dumps(payload)),
    )
    return payload
log=logging.getLogger(__name__)

def retry_unavailable(fn, pause=time.sleep):
    # Retry only explicit upstream 503, not ambiguous network failures or quotas.
    started=time.monotonic()
    for attempt in range(3):
        try:
            return fn(attempt)
        except HTTPError as exc:
            if exc.code!=503 or attempt==2 or time.monotonic()-started>12:
                raise
            exc.close()
            pause(2**(attempt+1))

def schedule(attempt, now, provider='gemini'):
    due=attempt+INTERVAL if attempt else now
    return {"next_analysis_at":due.isoformat(),"interval_seconds":300,
            "server_time":now.isoformat(),
            "auto_enabled":provider=="gemini" and os.getenv("SENTIMENT_AUTO_ENABLED","0")=="1",
            "configured":cloudflare_client.configured() if provider=="cloudflare" else bool(os.getenv("GEMINI_API_KEY" if provider=="gemini" else "GROQ_API_KEY" if provider=="groq" else "OPENROUTER_API_KEY")),
            "configured_model":cloudflare_client.MODEL if provider=="cloudflare" else os.getenv("GEMINI_MODEL","gemini-3.1-flash-lite") if provider=="gemini" else os.getenv("GROQ_SENTIMENT_MODEL","openai/gpt-oss-20b") if provider=="groq" else os.getenv("OPENROUTER_MODEL","openrouter/free")}

def failure_message(stage, code, provider):
    name="Google News" if stage=="news" else provider.capitalize()
    if code==503:
        return name+" is temporarily unavailable or overloaded. Try again after the cooldown."
    if code==429:
        return name+" has reached a request or account quota. Check provider limits."
    if code in (401,403):
        return name+" denied access. Check credentials, permissions or provider access."
    if code==404:
        return name+" endpoint or configured model is unavailable."
    return name+" request failed. Check connectivity and configuration."

@api_view(["GET","POST"])
def sentiment(request, provider="gemini"):
    if provider not in ("gemini","groq","openrouter","cloudflare"):
        return Response({"reason":"UNKNOWN_PROVIDER"},status=404)
    history="sentiment_history" if provider=="gemini" else "groq_sentiment_history" if provider=="groq" else f"{provider}_sentiment_history"
    attempts=headline_attempt_table(provider)
    lock_id=HEADLINE_LOCKS[provider]
    if request.method=="POST" and request.content_type!="application/json":
        return Response({"reason":"JSON_REQUIRED"},status=415)
    timing={}
    try:
        with connection() as conn:
            now=datetime.now(timezone.utc)
            if request.method=="POST":
                if not conn.execute("SELECT pg_try_advisory_lock(%s)",(lock_id,)).fetchone()[0]:
                    return Response({"reason":"ANALYSIS_RUNNING"},status=409)
            row=conn.execute(f"SELECT created_at,payload FROM {history} ORDER BY created_at DESC LIMIT 1").fetchone()
            attempt=conn.execute(f"SELECT attempted_at FROM {attempts} WHERE id=1").fetchone()
            last=attempt[0] if attempt else None
            timing=schedule(last,now,provider)
            status=conn.execute("SELECT payload FROM sentiment_provider_status WHERE provider=%s",(provider,)).fetchone()
            health=status[0] if status else {}
            if request.method=="GET":
                # A process killed during analysis must not appear running forever.
                if health.get("state")=="RUNNING" and last and now-last>timedelta(seconds=150):
                    health=dict(health,state="INTERRUPTED",message="Previous request did not finish.")
                timing["attempt_status"]=health
                if row:
                    return Response(dict(row[1],created_at=row[0].isoformat(),cached=True,stale=now-row[0]>timedelta(hours=2),**timing))
                return Response({"reason":"NO_ANALYSIS",**timing})
            if not timing["configured"]:
                return Response({"reason":"PROVIDER_NOT_CONFIGURED",**timing},status=503)
            if last and now-last<INTERVAL:
                return Response({"reason":"COOLDOWN_5_MIN",**timing},status=429)
            conn.execute(f"INSERT INTO {attempts}(id,attempted_at) VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET attempted_at=EXCLUDED.attempted_at",(now,))
            def save_state(state, stage, **fields):
                payload=write_headline_status(conn,provider,now,state,stage,**fields)
                conn.commit()
                return payload
            save_state("RUNNING","news")
            stage="news"
            news_ok=False
            try:
                items=headlines()
                if not items:
                    raise ValueError("No recent headlines")
                news_ok=True
                stage="ai"
                save_state("RUNNING",stage,news_ok=True,headline_count=len(items))
                data=retry_unavailable(lambda retry:({"gemini":analyze,"groq":analyze_groq,"openrouter":analyze_openrouter,"cloudflare":analyze_cloudflare}[provider])(items,timeout=10 if retry else (60 if provider=="openrouter" else 25)))
            except HTTPError as exc:
                code=exc.code
                exc.close()
                health=save_state("FAILED",stage,news_ok=news_ok,http_status=code,message=failure_message(stage,code,provider))
                log.warning("Sentiment %s %s upstream HTTP %s",provider,stage,code)
                return Response({"reason":"UPSTREAM_HTTP_"+str(code),"attempt_status":health,**schedule(now,datetime.now(timezone.utc),provider)},status=503)
            except ResponseError as exc:
                name="Cloudflare" if provider=="cloudflare" else "OpenRouter"
                message=f"{name} could not return a complete headline analysis. Try again when analysis is available or choose another free model."
                health=save_state("FAILED",stage,news_ok=news_ok,message=message)
                log.warning("Sentiment %s %s validation failed: %s",provider,stage,exc.code)
                return Response({"reason":exc.code,"attempt_status":health,**schedule(now,datetime.now(timezone.utc),provider)},status=503)
            except TimeoutError:
                health=save_state("FAILED",stage,news_ok=news_ok,message="Request timed out. Previous analysis preserved.")
                return Response({"reason":"REQUEST_TIMEOUT","attempt_status":health,**schedule(now,datetime.now(timezone.utc),provider)},status=504)
            except Exception as exc:
                health=save_state("FAILED",stage,news_ok=news_ok,message=failure_message(stage,None,provider))
                log.warning("Sentiment %s %s failed: %s",provider,stage,type(exc).__name__)
                return Response({"reason":"SENTIMENT_UNAVAILABLE","attempt_status":health,**schedule(now,datetime.now(timezone.utc),provider)},status=503)
            finished=datetime.now(timezone.utc)
            conn.execute(f"INSERT INTO {history}(created_at,payload) VALUES(%s,%s::jsonb)",(finished,json.dumps(data)))
            health=save_state("SUCCESS","ai",news_ok=True,headline_count=len(items))
            return Response(dict(data,created_at=finished.isoformat(),cached=False,stale=False,attempt_status=health,**schedule(now,finished,provider)))
    except Exception as exc:
        log.warning("Sentiment %s service unavailable: %s",provider,type(exc).__name__)
        return Response({"reason":"SENTIMENT_UNAVAILABLE",**timing},status=503)
