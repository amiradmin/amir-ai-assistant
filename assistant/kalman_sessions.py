"""Conservative continuity policy: bridge only fully evidenced closed intervals."""
from math import isfinite

def closure_policy(records):
    closed=sorted((a,b) for a,b,state in records if state=="closed")
    active=[(a,b) for a,b,state in records if state=="active"]
    def gap(previous,following,step):
        start,end=previous+step,following
        if end<=start or (following-previous)%step or end-start>7*86400:
            return False
        if any(a<end and b>start for a,b in active):
            return False
        cursor=start
        for a,b in closed:
            if a<=cursor<b:
                cursor=b
            if cursor>=end:
                return True
        return False
    return gap

def adjacent(previous,following,step,gap=None):
    return following-previous==step or bool(gap and gap(previous,following,step))

def tail(bars,step,gap=None,sources=("ea_utc",)):
    result=[]
    for b in bars:
        if b.get("source") not in sources or not isfinite(b["close"]) or b["close"]<=0:
            result=[]
            continue
        if result and (result[-1]["source"]!=b["source"] or not adjacent(result[-1]["time"],b["time"],step,gap)):
            result=[]
        result.append(b)
    return result
