"""V10: discounted directional expert rewards, separate from price learning."""
import math
from assistant.kalman_online_v9 import CORE,RIDGE,DECAY,FLOOR
COST=2.
MARGIN=1.
MIN_COMPLETED=30
MIN_REGIME=50
MIN_VOTE=.65
NAMES=tuple(k for k in CORE if k!="LAST_PRICE")
RIDGE_NAMES=tuple(k for k in RIDGE if k!="LAST_PRICE")

def action(p,r):
    move=10000*(p/r-1)
    return 1 if move>COST+MARGIN else -1 if move<-(COST+MARGIN) else 0

def initial(names):
    return {"n":0,"experts":{k:{"buy":{"mass":0.,"reward":0.,"n":0,"hits":0},
        "sell":{"mass":0.,"reward":0.,"n":0,"hits":0}} for k in names}}

def update(s,p,a,r,names):
    if not all(math.isfinite(v) and v>0 for v in [a,r,*[p[k] for k in names]]):
        raise ValueError("Invalid source prices")
    ret=10000*(a/r-1)
    s["n"]+=1
    for k in names:
        d=action(p[k],r)
        for side,sign in (("buy",1),("sell",-1)):
            v=s["experts"][k][side]
            v["mass"]*=DECAY
            v["reward"]*=DECAY
            if d==sign:
                net=d*ret-COST
                hit=d*ret>0
                v["mass"]+=1
                v["reward"]+=.7*(1 if hit else -1)+.3*max(-1,min(1,net/40))
                v["n"]+=1
                v["hits"]+=int(hit)
    return s

def weights(s,names,side):
    # Shrink sparse directional evidence toward zero using a prior mass of 10.
    raw={k:math.exp(2*s["experts"][k][side]["reward"]/(10+s["experts"][k][side]["mass"])) for k in names}
    total=sum(raw.values())
    return {k:FLOOR+(1-len(names)*FLOOR)*raw[k]/total for k in names}

def forecast(s,p,r,names,ready):
    w={side:weights(s,names,side) for side in ("buy","sell")}
    actions={k:action(p[k],r) for k in names}
    scores={"buy":sum(w["buy"][k] for k in names if actions[k]==1),
            "sell":sum(w["sell"][k] for k in names if actions[k]==-1)}
    def choose(b,s):
        return 1 if b>=MIN_VOTE and b-s>=.2 else -1 if s>=MIN_VOTE and s-b>=.2 else 0
    d=choose(scores["buy"],scores["sell"]) if ready else 0
    equal=choose(sum(v==1 for v in actions.values())/len(names),sum(v==-1 for v in actions.values())/len(names))
    return {**actions,"V10_DIRECTIONAL":d,"EQUAL_VOTE":equal,"WAIT":0},w,scores
