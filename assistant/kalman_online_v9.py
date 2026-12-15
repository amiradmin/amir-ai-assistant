"""V9 online expert weighting: exponentially discounted full-information losses."""
import math
CORE=("ORIGINAL","ADAPTIVE","DQN_V4","DQN_V5","LAST_PRICE")
RIDGE=CORE+("RIDGE_RECORDED",)
MIN_COMPLETED=30
DECAY=.97
ETA=2.
FLOOR=.02

def initial(names):
    return {"n":0,"loss":{k:0. for k in names},"recent":{k:0. for k in names},"mass":0.}

def update(state,predictions,actual,reference,names):
    if not all(math.isfinite(v) and v>0 for v in [actual,reference,*[predictions[k] for k in names]]):
        raise ValueError("Invalid completed prices")
    result={"n":state["n"]+1,"mass":DECAY*state["mass"]+1,"loss":{},"recent":{}}
    for k in names:
        loss=10000*abs(predictions[k]-actual)/reference
        result["loss"][k]=state["loss"][k]+loss
        result["recent"][k]=DECAY*state["recent"][k]+loss
    return result

def weights(state,names):
    if state["n"]<MIN_COMPLETED:return {k:1/len(names) for k in names}
    values={k:state["recent"][k]/state["mass"] for k in names}
    best=min(values.values())
    raw={k:math.exp(-ETA*(v-best)/20) for k,v in values.items()}
    total=sum(raw.values())
    return {k:FLOOR+(1-len(names)*FLOOR)*raw[k]/total for k in names}

def forecast(state,predictions,names):
    w=weights(state,names)
    return sum(w[k]*predictions[k] for k in names),sum(predictions[k] for k in names)/len(names),w
