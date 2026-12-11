from datetime import datetime,timezone
import logging,os,math
from urllib.error import HTTPError
from psycopg.types.json import Jsonb
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection,fetch_bars
from assistant.gemini.engine import analyze
from . import h4_feed, recovery, direct_forecasts
from .sentiment import HEADLINE_LOCKS, INTERVAL as HEADLINE_COOLDOWN, headline_attempt_table, write_headline_status
from assistant.sentiment import headlines
from assistant import cloudflare_client
from assistant.openrouter_client import ResponseError
from assistant.gemini.evidence import technical_evidence,fundamental_evidence,litefinance_session_gap

PROVIDERS={
    "gemini":("gemini_skill_reports","gemini_skill_attempt","sentiment_history",847124,"GEMINI_API_KEY"),
    "cloudflare":("cloudflare_skill_reports","cloudflare_skill_attempt","cloudflare_sentiment_history",847130,"CLOUDFLARE_API_TOKEN"),
    "openrouter":("openrouter_skill_reports","openrouter_skill_attempt","openrouter_sentiment_history",847128,"OPENROUTER_API_KEY"),
    "groq":("groq_skill_reports","groq_skill_attempt","groq_sentiment_history",847126,"GROQ_API_KEY"),
}
INTERVAL=300

def due_headline_items(conn, provider, news_table, now, refresh_seconds):
    news = conn.execute(f"SELECT created_at,payload FROM {news_table} ORDER BY created_at DESC LIMIT 1").fetchone()
    if refresh_seconds is None or (news and (now - news[0]).total_seconds() < refresh_seconds):
        return news, []
    if not conn.execute("SELECT pg_try_advisory_lock(%s)", (HEADLINE_LOCKS[provider],)).fetchone()[0]:
        return news, []

    # A manual refresh may have finished between the first read and lock acquisition.
    news = conn.execute(f"SELECT created_at,payload FROM {news_table} ORDER BY created_at DESC LIMIT 1").fetchone()
    if news and (now - news[0]).total_seconds() < refresh_seconds:
        return news, []
    attempts = headline_attempt_table(provider)
    attempt = conn.execute(f"SELECT attempted_at FROM {attempts} WHERE id=1").fetchone()
    if attempt and now - attempt[0] < HEADLINE_COOLDOWN:
        return news, []

    conn.execute(
        f"INSERT INTO {attempts}(id,attempted_at) VALUES(1,%s) "
        "ON CONFLICT(id) DO UPDATE SET attempted_at=EXCLUDED.attempted_at", (now,)
    )
    try:
        items = headlines()
        if not items:
            raise ValueError("No recent headlines")
    except Exception as exc:
        if isinstance(exc, HTTPError):
            exc.close()
        logging.getLogger(__name__).warning("Scheduled %s headline fetch failed: %s", provider, type(exc).__name__)
        write_headline_status(conn, provider, now, "FAILED", "news", news_ok=False,
                              message="Could not fetch recent headlines. Previous analysis preserved.")
        return news, []
    write_headline_status(conn, provider, now, "RUNNING", "ai", news_ok=True, headline_count=len(items))
    return news, items


@api_view(["GET","POST"])
def skills(request,provider="gemini"):
    if provider not in PROVIDERS:return Response({"reason":"UNKNOWN_PROVIDER"},status=404)
    reports,attempts,news_table,lock_id,key=PROVIDERS[provider]
    configured=cloudflare_client.configured() if provider=="cloudflare" else bool(os.getenv(key))
    model=cloudflare_client.MODEL if provider=="cloudflare" else os.getenv("GEMINI_MODEL","gemini-3.1-flash-lite") if provider=="gemini" else os.getenv("GROQ_SENTIMENT_MODEL","openai/gpt-oss-20b") if provider=="groq" else os.getenv("OPENROUTER_MODEL","openrouter/free")
    meta={"configured":configured,"configured_model":model,"provider":provider,"interval_seconds":INTERVAL}
    retry=0
    try:
        with connection() as conn:
            if request.method=="POST":
                if request.content_type!="application/json":return Response({"reason":"JSON_REQUIRED"},status=415)
                headline_refresh = request.data.get("headline_refresh_seconds") if isinstance(request.data, dict) else None
                if headline_refresh is not None and (type(headline_refresh) is not int or headline_refresh < 300):
                    return Response({"reason": "INVALID_HEADLINE_INTERVAL"}, status=400)
                if not configured:return Response({"reason":"PROVIDER_NOT_CONFIGURED",**meta},status=503)
                if not conn.execute("SELECT pg_try_advisory_lock(%s)",(lock_id,)).fetchone()[0]:return Response({"reason":"RUNNING",**meta},status=409)
            now=datetime.now(timezone.utc)
            attempt=conn.execute(f"SELECT attempted_at FROM {attempts} WHERE id=1").fetchone()
            retry=max(0,math.ceil(INTERVAL-(now-attempt[0]).total_seconds())) if attempt else 0
            if request.method=="GET":
                row=conn.execute(f"SELECT created_at,payload FROM {reports} ORDER BY created_at DESC LIMIT 1").fetchone()
                h4 = recovery.h4_status(conn, now, include_indicators=False)
                if not row:
                    return Response({"reason": "NO_REPORT", "retry_after": retry, "h4_feed": h4, **meta})
                report = row[1]
                saved = report.get("timeframes", {}).get("H4", {})
                source = report.get("evidence", {}).get("technical", {}).get("H4", {})
                if (source.get("continuity_policy") != h4_feed.POLICY or h4.get("stale", True)
                        or saved.get("as_of") != h4.get("as_of")):
                    report.setdefault("timeframes", {})["H4"] = {
                        "score": None, "stale": True, "provisional": False,
                        "reason": h4.get("reason") or "Run timeframe analysis for the latest verified H4 candle.",
                        "as_of": h4.get("as_of"), "evidence_status": h4["status"],
                    }
                return Response(dict(report, created_at=row[0].isoformat(), retry_after=retry, h4_feed=h4, **meta))
            if retry:return Response({"reason":"COOLDOWN","retry_after":retry,**meta},status=429)
            synchronized = isinstance(request.data, dict) and request.data.get("synchronized_forecast") is True
            frozen = None
            if synchronized:
                # Separate committed snapshot transaction, serialized across provider calls.
                with connection() as snapshot_conn:
                    snapshot_conn.autocommit = True
                    snapshot_conn.execute("SELECT pg_advisory_lock(847167)")
                    snapshot_conn.autocommit = False
                    snapshot_conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                    frozen = direct_forecasts.get_snapshot(snapshot_conn, datetime.now(timezone.utc))
                if frozen is None:
                    return Response({"reason":"FORECAST_DATA_NOT_READY",**meta},status=409)
            news, headline_items = due_headline_items(conn, provider, news_table, now, headline_refresh)
            fundamental={"status":"NO_NEWS"}
            if news:
                fundamental=fundamental_evidence(news[1],news[0],now)
            technical = {tf: technical_evidence(fetch_bars(conn, "XAUUSD_l", tf, 500), minutes,
                                                now, litefinance_session_gap)
                         for tf, minutes in (("M15", 15), ("H1", 60))}
            technical["H4"] = recovery.h4_status(conn, now)
            evidence = frozen if frozen is not None else {"symbol": "XAUUSD_l", "fundamental": fundamental, "technical": technical}
            conn.execute(f"INSERT INTO {attempts} VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET attempted_at=EXCLUDED.attempted_at",(now,))
            conn.commit()
            retry=INTERVAL
            try:
                report = analyze(evidence, provider=provider, headline_items=headline_items) if headline_items else analyze(evidence, provider=provider)
            except Exception:
                if headline_items:
                    write_headline_status(conn, provider, now, "FAILED", "ai", news_ok=True,
                                          message="Combined analysis failed. Previous headline analysis preserved.")
                    conn.commit()
                raise
            if headline_items:
                headline_report = report.pop("headline_analysis", None)
                if headline_report is None:
                    write_headline_status(conn, provider, now, "FAILED", "ai", news_ok=True,
                                          message="Incomplete headline analysis. Previous analysis preserved.")
                else:
                    conn.execute(f"INSERT INTO {news_table}(created_at,payload) VALUES(%s,%s)",
                                 (datetime.now(timezone.utc), Jsonb(headline_report)))
                    write_headline_status(conn, provider, now, "SUCCESS", "ai", news_ok=True,
                                          headline_count=len(headline_items))
            if frozen is not None:
                direct_forecasts.save_forecasts(conn, provider, report, datetime.now(timezone.utc))
            stamp=conn.execute(f"INSERT INTO {reports}(payload) VALUES(%s) RETURNING created_at",(Jsonb(report),)).fetchone()[0]
            return Response(dict(report,created_at=stamp.isoformat(),retry_after=max(0,math.ceil(INTERVAL-(datetime.now(timezone.utc)-now).total_seconds())),**meta))
    except HTTPError as exc:
        code=exc.code
        exc.close()
        message=f"{provider.capitalize()} is temporarily unavailable or overloaded." if code==503 else f"{provider.capitalize()} request failed (HTTP {code}). Check provider access and limits."
        return Response({"reason":provider.upper()+"_HTTP_"+str(code),"message":message,"retry_after":retry,**meta},status=503)
    except ResponseError as exc:
        logging.getLogger(__name__).warning("Skill report %s validation failed: %s",provider,exc.code)
        return Response({"reason":exc.code,"message":("Cloudflare" if provider=="cloudflare" else "OpenRouter")+" returned an unusable response ("+exc.code+"). Try another free model or retry after cooldown.","retry_after":retry,**meta},status=503)
    except TimeoutError:
        return Response({"reason":"REQUEST_TIMEOUT","message":"Analysis timed out. Previous report preserved.","retry_after":retry,**meta},status=504)
    except ValueError as exc:
        safe={"Invalid report","Invalid timeframe assessments","Invalid timeframe assessment","Invalid timeframe score","Invalid timeframe explanation","Invalid configuration"}
        reason=str(exc) if str(exc) in safe else "Invalid evidence or response"
        logging.getLogger(__name__).warning("Skill report %s validation failed: %s",provider,reason)
        return Response({"reason":"INVALID_REPORT","message":reason+". Previous report preserved.","retry_after":retry,**meta},status=503)
    except Exception as exc:
        logging.getLogger(__name__).exception("Skill report %s failed: %s",provider,type(exc).__name__)
        return Response({"reason":"SKILL_REPORT_UNAVAILABLE","retry_after":retry,**meta},status=503)

@api_view(["GET"])
def skill_history(request,provider="gemini"):
    if provider not in PROVIDERS:return Response({"reason":"UNKNOWN_PROVIDER"},status=404)
    reports=PROVIDERS[provider][0]
    try:
        with connection() as conn:
            rows=conn.execute(f"SELECT created_at,payload FROM {reports} ORDER BY created_at DESC LIMIT 20").fetchall()
        return Response({"reports":[dict(payload,created_at=stamp.isoformat()) for stamp,payload in rows]})
    except Exception:
        return Response({"reason":"HISTORY_UNAVAILABLE"},status=503)
