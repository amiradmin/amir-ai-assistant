"""Read-only, unvalidated trend-pullback research. Never authorizes execution."""
import math
import statistics

def ema(values,n):
    x=values[0]
    for v in values[1:]:
        x+=(v-x)*2/(n+1)
    return x

def evaluate(frames,account,now,news=None,*,bar_sources=("ea_utc",)):
    checks=[]
    result={"version":1,"symbol":"XAUUSD_l","decision":"WAIT","mode":"RESEARCH_ONLY","validated":False,"execution_enabled":False,"checks":checks,"candidate":None,"evaluated_at":now,"fundamental":news or {"status":"NO_REPORT"}}
    def check(name,ok,detail):
        checks.append({"name":name,"passed":bool(ok),"detail":detail})
        return ok
    clean={}
    for tf,step in (("H1",3600),("M15",900),("M5",300)):
        bars=frames.get(tf,[])[-60:]
        valid=len(bars)==60 and all(b.get("source") in bar_sources and all(math.isfinite(b[k]) and b[k]>0 for k in ("open","high","low","close")) and b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"] for b in bars)
        valid=valid and all(b["time"]-a["time"]==step for a,b in zip(bars,bars[1:]))
        fresh=valid and 0<=now-bars[-1]["time"]-step<=step
        check(tf+" closed candles",fresh,"60 consecutive verified UTC live bars; latest close within one interval")
        if fresh:clean[tf]=bars
    a=account or {}
    quote_age=now-a.get("quote_time",0)
    bid,ask=a.get("bid",0),a.get("ask",0)
    quote=bool(a.get("connected") and a.get("symbol")=="XAUUSD_l" and 0<=now-a.get("received_at",0)<=45 and 0<=quote_age<=30 and math.isfinite(bid) and math.isfinite(ask) and 0<bid<=ask)
    check("MT5 quote",quote,"Single account, heartbeat <=45s, quote <=30s")
    check("Economic calendar",False,"Verified high-impact calendar not integrated")
    check("Position sizing",False,"Broker contract specification and account denomination not verified")
    check("Strategy validation",False,"No cost-adjusted out-of-sample validation")
    if len(clean)!=3 or not quote:return result
    h,m,f=(clean[k] for k in ("H1","M15","M5"))
    def direction(b):
        c=[x["close"] for x in b]
        fast,slow=ema(c,20),ema(c,50)
        return 1 if c[-1]>fast>slow else -1 if c[-1]<fast<slow else 0
    side=direction(h)
    aligned=check("Trend alignment",side!=0 and side==direction(m),"H1 and M15 close / EMA20 / EMA50")
    atr=statistics.mean(max(b["high"]-b["low"],abs(b["high"]-a["close"]),abs(b["low"]-a["close"])) for a,b in zip(f[-15:-1],f[-14:]))
    if not aligned or atr<=0:return result
    zone=ema([b["close"] for b in f[:-1]],20)
    prior=f[-4:-1]; last=f[-1]
    touched=any(b["low"]<=zone<=b["high"] for b in prior)
    confirmed=last["close"]>max(b["high"] for b in prior) and last["close"]>last["open"] if side==1 else last["close"]<min(b["low"] for b in prior) and last["close"]<last["open"]
    pullback=check("Pullback and confirmation",touched and confirmed,"Prior three M5 bars touch EMA20; closed candle breaks their range")
    spread=ask-bid
    acceptable=check("Spread",spread<=0.15*atr,"Quote spread <=15% of M5 ATR")
    entry=ask if side==1 else bid
    chase=check("Entry distance",abs(entry-last["close"])<=0.25*atr,"Quote within 0.25 ATR of confirmation close")
    stop=min(b["low"] for b in prior+[last])-0.2*atr if side==1 else max(b["high"] for b in prior+[last])+0.2*atr+spread
    risk=(entry-stop)*side
    distance=check("Stop distance",0.5*atr<=risk<=3*atr,"Structural stop between 0.5 and 3 ATR")
    if pullback and acceptable and chase and distance:
        result["candidate"]={"side":"BUY" if side==1 else "SELL","entry":entry,"stop":stop,"target":entry+side*2*risk,"gross_reward_risk":2,"position_size":None,"label":"UNVALIDATED_RESEARCH_SETUP"}
    return result
