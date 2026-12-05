"""Gap-aware diagnostics; never silently bridge unverified closures."""
import re
from datetime import datetime,timezone
from collections import Counter
from .engine import indicators

def technical_evidence(bars,minutes,now):
    strict=indicators(bars,minutes,now)
    gaps=Counter()
    for a,b in zip(bars,bars[1:]):
        delta=b["time"]-a["time"]
        if delta!=minutes*60:
            gaps[str(delta)]+=1
    strict["gap_counts_seconds"]=dict(gaps)
    strict["continuity_policy"]="STRICT_UNTIL_BROKER_CALENDAR_VERIFIED"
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
