"""V11 conservative combined research decisions; no order execution."""
from math import isfinite
from assistant.kalman_online_v10 import COST,MARGIN,MIN_COMPLETED
MIN_ALIGNMENT=3
MAX_DISAGREEMENT=40.
def decide(rows,volatility_bps):
    """Five matched rows with issuance-time state, in horizon order."""
    out=[]
    valid=volatility_bps is not None and isfinite(volatility_bps) and volatility_bps>0
    moves=[10000*(v["price"]/v["reference"]-1) for v in rows]
    for i,v in enumerate(rows):
        d=v["direction"];move=moves[i]
        alignment=sum(d*m>COST+MARGIN and w["direction"]==d and min(w["n9"],w["n10"])>=MIN_COMPLETED for m,w in zip(moves,rows)) if d else 0
        reasons=[]
        if min(v["n9"],v["n10"])<MIN_COMPLETED:reasons.append("LEARNING_WARMUP")
        if not d:reasons.append("DIRECTIONAL_ABSTENTION")
        if d and d*move<=COST+MARGIN:reasons.append("PRICE_DIRECTION_DISAGREEMENT")
        if alignment<MIN_ALIGNMENT:reasons.append("INSUFFICIENT_HORIZON_ALIGNMENT")
        if v["spread_bps"]>MAX_DISAGREEMENT:reasons.append("EXPERT_DISAGREEMENT")
        if not valid or v["regime"]=="UNKNOWN":reasons.append("RISK_CONTEXT_UNAVAILABLE")
        risk=None if not valid else volatility_bps*((i+1)**.5)
        ratio=None if not valid else max(0.,abs(move)-COST)/risk
        if ratio is not None and ratio<1:reasons.append("LOW_MOVE_TO_VOLATILITY")
        if v["regime"]=="HIGH_VOLATILITY":reasons.append("HIGH_VOLATILITY")
        out.append(dict(action=0 if reasons else d,reasons=reasons or ["ALIGNED_RESEARCH_POLICY"],
            expected_move_bps=move,alignment=alignment,volatility_proxy_bps=risk,
            move_to_volatility=ratio,spread_bps=v["spread_bps"],v9_price=v["price"],
            v10_direction=d,buy_score=v["scores"]["buy"],sell_score=v["scores"]["sell"],
            n9=v["n9"],n10=v["n10"],regime=v["regime"]))
    return out
