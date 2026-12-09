"""Gap-aware diagnostics; never silently bridge unverified closures."""
import re
from datetime import datetime, timedelta, timezone
from collections import Counter
from zoneinfo import ZoneInfo
from .engine import indicators

BROKER_TIME = ZoneInfo("Europe/Helsinki")
NEW_YORK_TIME = ZoneInfo("America/New_York")

def litefinance_session_gap(previous, following, minutes):
    """Recognize M15/H1 buckets outside the published LiteFinance sessions."""
    step = minutes * 60
    if minutes not in (15, 60) or following - previous <= step or (following - previous) % step:
        return False
    first = datetime.fromtimestamp(previous, BROKER_TIME)
    last = datetime.fromtimestamp(following, BROKER_TIME)
    if first.minute % minutes or first.second or last.minute % minutes or last.second:
        return False
    # LiteFinance XAUUSD sessions (server time): Monday 01:06, Tue–Fri
    # 01:02, close 23:59. https://my.litefinance.org/trading/info?symbol=XAUUSD
    for timestamp in range(previous + step, following, step):
        bar = datetime.fromtimestamp(timestamp, BROKER_TIME)
        if bar.weekday() >= 5:
            continue
        minute = bar.hour * 60 + bar.minute
        session_open = 66 if bar.weekday() == 0 else 62
        if minute < 1439 and minute + minutes > session_open:
            return False
        # The broker can shift sessions earlier when US and European DST
        # differ. In those weeks treat either schedule as potentially open.
        if bar.dst() != bar.astimezone(NEW_YORK_TIME).dst() and minute + minutes > session_open - 60:
            return False
    return True


def technical_evidence(bars,minutes,now,scheduled_gap=None):
    strict=indicators(bars,minutes,now,scheduled_gap)
    gaps=Counter()
    for a,b in zip(bars,bars[1:]):
        delta=b["time"]-a["time"]
        if delta!=minutes*60:
            gaps[str(delta)]+=1
    strict["gap_counts_seconds"]=dict(gaps)
    strict["continuity_policy"] = (
        "LITEFINANCE_XAUUSD_PUBLISHED_SESSION" if scheduled_gap else "STRICT_CONTIGUOUS"
    )
    # Separate observed-bar research view, not a continuity assertion.
    if len(bars)>=50 and strict.get("status")=="INSUFFICIENT_OR_UNCLOSED" and bars[-1]["time"]+minutes*60<=now.timestamp():
        if all(b["time"]>a["time"] and (b["time"]-a["time"])%(minutes*60)==0 for a,b in zip(bars,bars[1:])):
            end=bars[-1]["time"]
            synthetic=[dict(b,time=end-(len(bars)-1-i)*minutes*60) for i,b in enumerate(bars)]
            provisional=indicators(synthetic,minutes,now)
            provisional.pop("contiguous_bars",None)
            provisional["observed_bars"]=len(bars)
            provisional["status"]="PROVISIONAL_GAPS_UNVERIFIED"
            provisional["method"]="Observed-bar indicators; gaps compressed for calculation only; no synthetic prices or database changes"
            strict["provisional"]=provisional
    return strict

def fundamental_evidence(payload,created,now):
    seen=set();items=[];duplicates=0;excluded=0
    for h in payload["headlines"]:
        title=h["title"]
        core=title.rsplit(" - ",1)[0]
        key=re.sub(r"[^a-z0-9]+"," ",core.casefold()).strip()
        if key in seen:
            duplicates+=1;continue
        seen.add(key)
        if re.search(r"\b(retail rates|lakh|24k|22k|18k|rs\s*\d)\b",core,re.I):
            excluded+=1;continue
        items.append({k:h[k] for k in ("title","published","score")})
    return {"created_at":created.isoformat(),"stale":(now-created).total_seconds()>7200,
        "headlines":items,"duplicates_removed":duplicates,"retail_excluded":excluded,
        "verification":"UNVERIFIED_HEADLINE_CLAIMS","score":round(sum(h["score"] for h in items)/len(items)) if items else None}
