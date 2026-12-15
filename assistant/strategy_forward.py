"""V15.2 server-side port of V15 scanner, fixed rule revision v15-r1."""
from math import isfinite
VERSION="v15-r1"
STRATEGIES=("pullback","breakout","support","resistance","range","compression")
def valid(b):
    return b.get("source")=="ea_utc" and all(isinstance(b.get(k),(float,int)) and isfinite(b[k]) for k in ("time","open","high","low","close")) and 0<b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"]
def mean(a):return sum(a)/len(a)
def tr(a,b):return max(b["high"]-b["low"],abs(b["high"]-a["close"]),abs(b["low"]-a["close"]))
def ema(bars,n):
    v=mean([b["close"] for b in bars[:n]])
    for b in bars[n:]:v+=2/(n+1)*(b["close"]-v)
    return v
def c(id,side,level,conditions):
    passed=sum(bool(v) for _,v in conditions)
    return dict(id=id,side=side,level=level,passed=passed,total=len(conditions),score=20*passed,conditions=[dict(label=k,passed=bool(v)) for k,v in conditions],status="PATTERN_MATCH" if passed==len(conditions) else "WATCH" if passed==len(conditions)-1 else "NOT_MATCHED")
def choose(a,b):
    if a["passed"]>b["passed"]:return a
    if b["passed"]>a["passed"]:return b
    return dict(a,side="NONE",level=None,status="AMBIGUOUS",alternatives=[a,b])
def scan(bars,step,now):
    tail=[]
    for b in reversed([b for b in bars if b["time"]+step<=now]):
        if not valid(b) or (tail and tail[-1]["time"]-b["time"]!=step):break
        tail.append(b)
        if len(tail)==80:break
    tail.reverse()
    if not tail or now>=tail[-1]["time"]+2*step:return dict(status="STALE_OR_UNVERIFIED",available=len(tail))
    if len(tail)<40:return dict(status="WARMING_UP",available=len(tail))
    b,p=tail[-1],tail[-2]
    pre,prior=tail[:-1],tail[-21:-1]
    atr=mean([tr(a,z) for a,z in zip(tail[-16:-2],tail[-15:-1])])
    older=mean([tr(a,z) for a,z in zip(tail[-31:-16],tail[-30:-15])])
    if not (atr>0 and older>0 and isfinite(atr) and isfinite(older)):return dict(status="INVALID_VOLATILITY",available=len(tail))
    support=min(v["low"] for v in prior);resistance=max(v["high"] for v in prior);width=resistance-support
    moving=ema(pre,20);slope=moving-ema(pre[:-5],20)
    path=sum(abs(z["close"]-a["close"]) for a,z in zip(prior,prior[1:]))
    efficiency=abs(prior[-1]["close"]-prior[0]["close"])/path if path>0 else 0
    ratio=atr/older;near=.35*atr;buffer=.15*atr
    up=slope>.15*atr and p["close"]>moving;down=slope<-.15*atr and p["close"]<moving
    bull=b["close"]>b["open"] and b["close"]>p["close"];bear=b["close"]<b["open"] and b["close"]<p["close"]
    ceiling=max(v["high"] for v in tail[-9:-1]);floor=min(v["low"] for v in tail[-9:-1])
    breakHigh=max(v["high"] for v in tail[-22:-2]);breakLow=min(v["low"] for v in tail[-22:-2])
    rows=[
 choose(c('pullback','UP',moving,[['Rising EMA and prior close above EMA',up],['Latest low tests EMA zone',abs(b['low']-moving)<=near],['Close recovers above EMA',b['close']>moving],['Bullish confirmation candle',bull],['Volatility ratio below 1.5',ratio<1.5]]),
 c('pullback','DOWN',moving,[['Falling EMA and prior close below EMA',down],['Latest high tests EMA zone',abs(b['high']-moving)<=near],['Close returns below EMA',b['close']<moving],['Bearish confirmation candle',bear],['Volatility ratio below 1.5',ratio<1.5]])),
 choose(c('breakout','UP',breakHigh,[['Previous close above earlier 20-bar high',p['close']>breakHigh+buffer],['Latest low retests breakout level',abs(b['low']-breakHigh)<=near],['Close holds above level',b['close']>breakHigh],['Bullish body',b['close']>b['open']],['Volatility ratio below 1.5',ratio<1.5]]),
 c('breakout','DOWN',breakLow,[['Previous close below earlier 20-bar low',p['close']<breakLow-buffer],['Latest high retests breakout level',abs(b['high']-breakLow)<=near],['Close holds below level',b['close']<breakLow],['Bearish body',b['close']<b['open']],['Volatility ratio below 1.5',ratio<1.5]])),
 c('support','UP',support,[['Low tests prior support',abs(b['low']-support)<=near],['Close above support buffer',b['close']>support+buffer],['Bullish confirmation candle',bull],['Lower wick at least 0.2 ATR',min(b['open'],b['close'])-b['low']>=.2*atr],['Volatility ratio below 1.5',ratio<1.5]]),
 c('resistance','DOWN',resistance,[['High tests prior resistance',abs(b['high']-resistance)<=near],['Close below resistance buffer',b['close']<resistance-buffer],['Bearish confirmation candle',bear],['Upper wick at least 0.2 ATR',b['high']-max(b['open'],b['close'])>=.2*atr],['Volatility ratio below 1.5',ratio<1.5]]),
 choose(c('range','UP',support,[['Prior efficiency below 0.35',efficiency<.35],['Range width at least 2 ATR',width>=2*atr],['Low tests range floor',abs(b['low']-support)<=near],['Close back inside lower half',b['close']>support and b['close']<support+width/2],['Bullish confirmation candle',bull]]),
 c('range','DOWN',resistance,[['Prior efficiency below 0.35',efficiency<.35],['Range width at least 2 ATR',width>=2*atr],['High tests range ceiling',abs(b['high']-resistance)<=near],['Close back inside upper half',b['close']<resistance and b['close']>support+width/2],['Bearish confirmation candle',bear]])),
 choose(c('compression','UP',ceiling,[['Prior volatility ratio at most 0.75',ratio<=.75],['Prior 8-bar range at most 3 ATR',ceiling-floor<=3*atr],['Close breaks prior 8-bar high',b['close']>ceiling+buffer],['Latest true range at least 1.3 ATR',tr(p,b)>=1.3*atr],['Bullish body',b['close']>b['open']]]),
 c('compression','DOWN',floor,[['Prior volatility ratio at most 0.75',ratio<=.75],['Prior 8-bar range at most 3 ATR',ceiling-floor<=3*atr],['Close breaks prior 8-bar low',b['close']<floor-buffer],['Latest true range at least 1.3 ATR',tr(p,b)>=1.3*atr],['Bearish body',b['close']<b['open']]]))
    ]

    regime="HIGH_VOLATILITY" if ratio>=1.5 else "VOLATILITY_COMPRESSION" if ratio<=.75 else "RANGE_BOUND" if efficiency<.35 else "BULLISH_TREND" if prior[-1]["close"]>prior[0]["close"] else "BEARISH_TREND"
    return dict(status="RESEARCH_ONLY",available=len(tail),origin=b["time"]+step,reference=b["close"],atr=atr,regime=regime,rows=rows)

def evaluate(bars,step,origin,side,atr):
    # Latency candle plus five holding candles, all exact and verified.
    if len(bars)!=6 or any(not valid(b) or b["time"]!=origin+i*step for i,b in enumerate(bars)):
        return None
    future=bars[1:];entry=future[0]["open"];d=1 if side=="UP" else -1
    stop=entry-d*1.25*atr;target=entry+d*2.5*atr
    if min(stop,target)<=0:return None
    exit=future[-1]["close"];status="TIME_EXIT"
    for b in future:
        if d*(b["open"]-stop)<=0:exit=b["open"];status="STOP_GAP";break
        if d*(b["open"]-target)>=0:exit=target;status="TARGET_GAP";break
        sl=b["low"]<=stop if d==1 else b["high"]>=stop
        tp=b["high"]>=target if d==1 else b["low"]<=target
        if sl:exit=stop;status="AMBIGUOUS_STOP_BOUND" if tp else "STOP";break
        if tp:exit=target;status="TARGET";break
    gross=10000*d*(exit-entry)/entry
    return dict(status=status,entry=entry,exit=exit,stop=stop,target=target,gross_bps=gross,net_bps=gross-2)
