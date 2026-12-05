from datetime import datetime,timezone
import logging
from urllib.error import HTTPError
from psycopg.types.json import Jsonb
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection,fetch_bars
from assistant.gemini.engine import indicators,analyze

@api_view(["GET","POST"])
def skills(request):
    try:
        with connection() as conn:
            row=conn.execute("SELECT created_at,payload FROM gemini_skill_reports ORDER BY created_at DESC LIMIT 1").fetchone()
            if request.method=="GET":
                return Response(dict(row[1],created_at=row[0].isoformat()) if row else {"reason":"NO_REPORT"})
            if request.content_type!="application/json":return Response({"reason":"JSON_REQUIRED"},status=415)
            if not conn.execute("SELECT pg_try_advisory_xact_lock(847124)").fetchone()[0]:return Response({"reason":"RUNNING"},status=409)
            now=datetime.now(timezone.utc)
            attempt=conn.execute("SELECT attempted_at FROM gemini_skill_attempt WHERE id=1").fetchone()
            if attempt and (now-attempt[0]).total_seconds()<1800:
                return Response({"reason":"COOLDOWN","retry_after":max(1,1800-int((now-attempt[0]).total_seconds()))},status=429)
            news=conn.execute("SELECT created_at,payload FROM sentiment_history ORDER BY created_at DESC LIMIT 1").fetchone()
            fundamental={"status":"NO_NEWS"}
            if news:
                fundamental={"created_at":news[0].isoformat(),"stale":(now-news[0]).total_seconds()>7200,
                    "headlines":[{"title":h["title"],"published":h["published"],"score":h["score"]} for h in news[1]["headlines"]],
                    "summary":news[1]["summary"],"score":news[1]["score"]}
            evidence={"symbol":"XAUUSD_l","fundamental":fundamental,"technical":{tf:indicators(fetch_bars(conn,"XAUUSD_l",tf,500),m,now) for tf,m in (("M15",15),("H1",60),("H4",240))}}
            conn.execute("INSERT INTO gemini_skill_attempt VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET attempted_at=EXCLUDED.attempted_at",(now,))
        report=analyze(evidence)
        with connection() as conn:
            stamp=conn.execute("INSERT INTO gemini_skill_reports(payload) VALUES(%s) RETURNING created_at",(Jsonb(report),)).fetchone()[0]
        return Response(dict(report,created_at=stamp.isoformat()))
    except HTTPError as exc:return Response({"reason":"GEMINI_HTTP_"+str(exc.code)},status=503)
    except Exception as exc:
        logging.getLogger(__name__).warning("Skill report failed: %s",type(exc).__name__)
        return Response({"reason":"SKILL_REPORT_UNAVAILABLE"},status=503)
