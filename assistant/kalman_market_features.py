"""Past-only OHLCV feature groups. No centered indicators or future pivots."""
from datetime import datetime, timezone
import numpy as np

GROUPS=("trend_momentum","volatility_candles","structure","volume","time")

def ema(x,n):
    value=float(x[0])
    for v in x[1:]:
        value+=(2/(n+1))*(v-value)
    return value

def groups_with_reason(history,step,short=False):
    minimum=24 if short else 51
    ema_windows=(5,12,20) if short else (9,21,50)
    rsi_window=9 if short else 14
    atr_window=10 if short else 14
    dx_window=10 if short else 14
    macd_fast,macd_slow=(6,19) if short else (12,26)
    level_window=12 if short else 20
    volume_window=18 if short else 20
    if len(history)<minimum:
        return None, 'INSUFFICIENT_HISTORY'
    bars=history[-180:]
    try:
        o,h,l,c,v=np.array([[b[k] for k in ("open","high","low","close","volume")] for b in bars],dtype=float).T
    except (KeyError,ValueError,TypeError):
        return None, 'MISSING_OR_NONNUMERIC_OHLCV'
    if not np.isfinite([o,h,l,c,v]).all() or np.any(l<=0) or np.any(h<np.maximum(o,c)) or np.any(l>np.minimum(o,c)) or np.any(v<0):
        return None, 'INVALID_OHLCV'
    ref=c[-1]
    d=np.diff(c)
    tr=np.maximum(h[1:]-l[1:],np.maximum(abs(h[1:]-c[:-1]),abs(l[1:]-c[:-1])))
    atr=max(float(np.mean(tr[-atr_window:])),ref*1e-8)
    up=np.diff(h); down=-np.diff(l)
    plus=np.where((up>down)&(up>0),up,0)
    minus=np.where((down>up)&(down>0),down,0)
    # Simple rolling directional index, not Wilder-smoothed ADX.
    dx=[]
    for i in range(len(plus)-dx_window+1,len(plus)+1):
        p=plus[i-dx_window:i].sum(); m=minus[i-dx_window:i].sum()
        dx.append(abs(p-m)/max(p+m,1e-12))
    gain=np.maximum(d[-rsi_window:],0).mean(); loss=np.maximum(-d[-rsi_window:],0).mean()
    rsi=gain/(gain+loss) if gain+loss>0 else .5
    recent_range=np.maximum(h[-5:]-l[-5:],ref*1e-8)
    resistance=max(h[-level_window-1:-1]); support=min(l[-level_window-1:-1])
    ts=datetime.fromtimestamp(bars[-1]["time"]+step,timezone.utc)
    hour=ts.hour+ts.minute/60
    result={
      "trend_momentum":np.array([10000*(ref/ema(c,n)-1) for n in ema_windows]+
          [rsi,10000*(ema(c,macd_fast)-ema(c,macd_slow))/ref,float(np.mean(dx)),10000*(ref/c[-11]-1)]),
      "volatility_candles":np.r_[10000*atr/ref,4*np.std(c[-20:])/ref,
          (c[-5:]-o[-5:])/recent_range,(h[-5:]-np.maximum(o[-5:],c[-5:]))/recent_range,
          (np.minimum(o[-5:],c[-5:])-l[-5:])/recent_range],
      "structure":np.array([(ref-support)/atr,(resistance-ref)/atr,
          (max(h[-10:])-max(h[-20:-10]))/atr,(min(l[-10:])-min(l[-20:-10]))/atr,
          float(ref>resistance),float(ref<support)]),
      "volume":np.array([np.log1p(v[-1])-np.log1p(np.mean(v[-volume_window-1:-1])),
          np.log1p(np.mean(v[-5:]))-np.log1p(np.mean(v[-volume_window-5:-5])),
          float(np.mean(v[-20:]>0))]),
      "time":np.array([np.sin(2*np.pi*hour/24),np.cos(2*np.pi*hour/24),
          np.sin(2*np.pi*ts.weekday()/7),np.cos(2*np.pi*ts.weekday()/7)])
    }
    return (result, None) if all(np.isfinite(a).all() for a in result.values()) else (None, 'NONFINITE_FEATURES')

def groups(history,step):
    return groups_with_reason(history,step)[0]
