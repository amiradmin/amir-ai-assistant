"""V26.2 bounded causal ensemble from previously evaluated rolling forecasts."""
from math import exp
from assistant.rolling_forecast import MODELS
KEY="ROLLING_LEARNED"
MIN_SAMPLES=30
WINDOW=120
def weights(rows):
    # rows newest first, one outcome per aligned target, same frame/horizon/phase.
    # Discount older losses; shrink toward equal weights until enough evidence.
    n=len(rows)
    if n<MIN_SAMPLES:return dict(zip(MODELS,[1/3]*3))
    mass=sum(.97**i for i in range(n))
    losses=[sum(.97**i*min(200,10000*abs(p[k]-a)/r) for i,(p,a,r) in enumerate(rows))/mass for k in MODELS]
    best=min(losses)
    raw=[exp(-(v-best)/5) for v in losses]
    return {k:.02+.94*v/sum(raw) for k,v in zip(MODELS,raw)}
def blend(predictions,w):
    return sum(predictions[k]*w[k] for k in MODELS)
