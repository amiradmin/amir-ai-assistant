"""V16 fixed evidence gate, learned ranking from prospective V15.2 outcomes only."""
from math import isfinite
from statistics import mean
VERSION="v16-r1"
MIN_GLOBAL=30
MIN_REGIME=20
MIN_DAYS=10
STRESS_COST=5
def evidence(rows):
    # rows are (origin, regime, gross_bps) in evaluation order.
    rows=[r for r in rows if isinstance(r[2],(float,int)) and isfinite(r[2])]
    if not rows:return dict(n=0,days=0,mean_bps=None,stress_bps=None,weighted_stress_bps=None)
    w=total=0.
    for _,_,gross in rows:
        w=.97*w+1;total=.97*total+gross-STRESS_COST
    return dict(n=len(rows),days=len({r[0].date() for r in rows}),
        mean_bps=mean(r[2]-2 for r in rows),stress_bps=mean(r[2]-STRESS_COST for r in rows),
        weighted_stress_bps=total/w)
def select(patterns,history,busy=False):
    candidates=[]
    for key,pattern,selected in patterns:
        all_rows=history.get(key,[])
        global_stats=evidence(all_rows)
        local=evidence([r for r in all_rows if r[1]==pattern["regime"]])
        reasons=[]
        if not selected or pattern["status"]!="PATTERN_MATCH" or pattern["side"] not in ("UP","DOWN"):reasons.append("NO_ELIGIBLE_PATTERN")
        if global_stats["n"]<MIN_GLOBAL or global_stats["days"]<MIN_DAYS:reasons.append("GLOBAL_WARMUP")
        if local["n"]<MIN_REGIME or local["days"]<MIN_DAYS:reasons.append("REGIME_WARMUP")
        if any(s["stress_bps"] is None or s["stress_bps"]<=0 or s["weighted_stress_bps"]<=0 for s in (global_stats,local)):reasons.append("NONPOSITIVE_STRESS_RETURN")
        candidates.append(dict(strategy=key,side=pattern["side"],regime=pattern["regime"],global_stats=global_stats,
            regime_stats=local,eligible=not reasons,reasons=reasons,score=local["weighted_stress_bps"]))
    ranked=sorted([c for c in candidates if c["eligible"]],key=lambda c:(-c["score"],c["strategy"]))
    winner=ranked[0] if ranked and not busy else None
    if winner and len(ranked)>1 and ranked[1]["side"]!=winner["side"] and abs(winner["score"]-ranked[1]["score"])<1:
        winner=None;reason="CONFLICTING_DIRECTIONS"
    else:reason="RESEARCH_SELECTION" if winner else "PORTFOLIO_WINDOW_RESERVED" if busy else "INSUFFICIENT_ELIGIBLE_EVIDENCE"
    return dict(strategy=winner["strategy"] if winner else None,side=winner["side"] if winner else "WAIT",reason=reason,candidates=candidates)
