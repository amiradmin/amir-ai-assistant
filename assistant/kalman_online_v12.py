"""V12: fixed, prospective paper setup geometry and OHLC evaluation."""
from math import isfinite
COST_BPS=2.
MIN_RR=1.5
HORIZON=5

def plan(reference,decision,history):
    d=decision["action"]
    result={"action":0,"reasons":list(decision["reasons"]),"regime":decision["regime"],
            "cost_bps":COST_BPS,"reference":reference}
    if d not in (-1,1):return result
    if len(history)<21:
        result["reasons"]=["INSUFFICIENT_OHLC_HISTORY"];return result
    bars=history[-21:]
    if not all(all(isfinite(b[k]) and b[k]>0 for k in ("open","high","low","close"))
        and b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"] for b in bars):
        result["reasons"]=["INVALID_OHLC"];return result
    atr=sum(max(b["high"]-b["low"],abs(b["high"]-a["close"]),abs(b["low"]-a["close"]))
            for a,b in zip(bars,bars[1:]))/20
    if atr<=0:
        result["reasons"]=["ZERO_ATR"];return result
    support=min(b["low"] for b in bars[:-1]);resistance=max(b["high"] for b in bars[:-1])
    target=decision["v9_price"]
    # Do not project through an observed nearby barrier.
    target=min(target,resistance) if d==1 and resistance>reference else max(target,support) if d==-1 and support<reference else target
    low=reference-.15*atr;high=reference+.15*atr
    stop=reference-d*1.25*atr
    worst=high if d==1 else low
    cost=worst*COST_BPS/10000
    risk=d*(worst-stop)+cost;reward=d*(target-worst)-cost
    rr=reward/risk if risk>0 else None
    result.update(atr=atr,support=support,resistance=resistance,entry_low=low,entry_high=high,
                  stop=stop,target=target,net_rr_worst=rr,risk_per_unit_worst=risk,
                  reasons=["SETUP_GEOMETRY_ACCEPTED"])
    if min(low,stop,target)<=0 or rr is None or rr<MIN_RR:
        result["reasons"]=["INSUFFICIENT_NET_REWARD_TO_RISK"];return result
    result["action"]=d
    return result

def evaluate(setup,bars):
    """Four complete future M15 bars, starting at the next open after issue.
    No intrabar limit fills. Stop/target collision gets conservative stop bound.
    """
    d=setup["action"]
    if not d:return {"status":"WAIT","net_bps":0.}
    if len(bars)!=4:return {"status":"UNRESOLVED_DATA","net_bps":None}
    if any(not all(isfinite(b[k]) and b[k]>0 for k in ("open","high","low","close"))
           or not b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"] for b in bars):
        return {"status":"UNRESOLVED_DATA","net_bps":None}
    entry=bars[0]["open"]
    if not setup["entry_low"]<=entry<=setup["entry_high"]:
        return {"status":"NO_FILL","net_bps":0.}
    stop,target=setup["stop"],setup["target"]
    def result(status,exit):
        return dict(status=status,entry=entry,exit=exit,net_bps=10000*d*(exit-entry)/entry-COST_BPS)
    for b in bars:
        if d*(b["open"]-stop)<=0:return result("STOP_GAP",b["open"])
        if d*(b["open"]-target)>=0:return result("TARGET_GAP",target)
        sl=b["low"]<=stop if d==1 else b["high"]>=stop
        tp=b["high"]>=target if d==1 else b["low"]<=target
        if sl and tp:return result("AMBIGUOUS_STOP_BOUND",stop)
        if sl:return result("STOP",stop)
        if tp:return result("TARGET",target)
    return result("TIME_EXIT",bars[-1]["close"])
