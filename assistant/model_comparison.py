"""V19 matched price diagnostics and conservative descriptive review gates."""
from math import isfinite
from statistics import mean
from collections import defaultdict
MODELS=("CHAMPION_DQN_V4","CHALLENGER_DQN_V4","CHAMPION_DQN_V5","CHALLENGER_DQN_V5","ORIGINAL","ADAPTIVE","LAST_PRICE")
MIN_N=100
MIN_DAYS=20
def valid(row):
    o,h,t,r,p,a=row
    return a is not None and isfinite(a) and a>0 and isfinite(r) and r>0 and all(isinstance(p.get(k),(float,int)) and isfinite(p[k]) and p[k]>0 for k in MODELS)
def nonoverlap(rows):
    end=None;out=[]
    for row in sorted(rows,key=lambda r:r[0]):
        if end is None or row[0]>=end:
            out.append(row);end=row[2]
    return out
def metrics(rows,key):
    n=len(rows)
    if not n:return dict(n=0,mae_bps=None,direction_accuracy=None,active_accuracy=None,coverage=None,net_bps_per_origin=None)
    def sign(v):return (v>0)-(v<0)
    errors=[];hits=[];active=[];net=[]
    for o,h,t,r,p,a in rows:
        errors.append(10000*abs(p[key]-a)/r)
        hits.append(sign(p[key]-r)==sign(a-r))
        move=10000*(p[key]-r)/r
        d=sign(move) if abs(move)>3 else 0
        if d:active.append(d==sign(a-r))
        net.append(d*10000*(a-r)/r-2*bool(d))
    return dict(n=n,mae_bps=mean(errors),direction_accuracy=mean(hits),
        active_accuracy=mean(active) if active else None,coverage=len(active)/n,net_bps_per_origin=mean(net))
def review(rows,model):
    rows=nonoverlap(rows)
    key="CHALLENGER_"+model
    base="CHAMPION_"+model
    m={k:metrics(rows,k) for k in (key,base,"LAST_PRICE","ORIGINAL","ADAPTIVE")}
    days=len({r[0].date() for r in rows})
    reasons=[]
    if len(rows)<MIN_N:reasons.append("INSUFFICIENT_NONOVERLAP")
    if days<MIN_DAYS:reasons.append("INSUFFICIENT_DATES")
    # Daily consistency is descriptive, not a significance test.
    by_day=defaultdict(list)
    for r in rows:by_day[r[0].date()].append(r)
    daily=[mean(10000*(abs(r[4][base]-r[5])-abs(r[4][key]-r[5]))/r[3] for r in v) for v in by_day.values()]
    positive=mean(v>0 for v in daily) if daily else None
    if rows:
        c=m[key];b=m[base]
        if c["mae_bps"]>=.99*min(m[k]["mae_bps"] for k in (base,"LAST_PRICE","ORIGINAL","ADAPTIVE")):reasons.append("MAE_GATE")
        if c["direction_accuracy"]<b["direction_accuracy"]:reasons.append("DIRECTION_GATE")
        if c["net_bps_per_origin"]<=max(0,b["net_bps_per_origin"]):reasons.append("NET_PROXY_GATE")
        if positive<.6:reasons.append("DAILY_CONSISTENCY_GATE")
    else:reasons.append("NO_OUTCOMES")
    return dict(n=len(rows),days=days,positive_day_fraction=positive,metrics=m,
        status="REVIEW_ELIGIBLE" if not reasons else "RETAIN_CHAMPION",reasons=reasons)
def summarize(rows):
    rows=[r for r in rows if valid(r)]
    return [dict(horizon=h,matched={k:metrics([r for r in rows if r[1]==h],k) for k in MODELS},
        reviews={model:review([r for r in rows if r[1]==h],model) for model in ("DQN_V4","DQN_V5")}) for h in range(1,6)]
