"""V14: descriptive performance of immutable, non-overlapping paper setups."""
from collections import Counter
from math import isfinite

def summarize(rows):
    # rows: origin, entry_at, target_at, setup, outcome, evaluated_at.
    # Reserve windows before inspecting any outcome.
    selected=[]; until=None
    for row in sorted(rows,key=lambda r:r[0]):
        if row[3].get("action") not in (-1,1):continue
        if until is not None and row[1]<until:continue
        selected.append(row);until=row[2]
    filled=[];counts=Counter();curve=[];total=peak=drawdown=0.;streak=worst_streak=0
    for row in selected:
        outcome=row[4] or {}
        v=outcome.get("net_bps")
        if not isinstance(v,(int,float)) or not isfinite(v):
            counts["pending" if row[4] is None else "unresolved"]+=1;continue
        if outcome.get("status")=="NO_FILL":
            counts["no_fill"]+=1;continue
        if "entry" not in outcome or "exit" not in outcome:
            counts["unresolved"]+=1;continue
        counts["filled"]+=1
        filled.append((row,v));total+=v;peak=max(peak,total);drawdown=max(drawdown,peak-total)
        streak=streak+1 if v<0 else 0;worst_streak=max(worst_streak,streak)
        curve.append(dict(time=row[2].isoformat(),cumulative_bps=total,drawdown_bps=peak-total))
    def metrics(values):
        n=len(values);wins=[v for v in values if v>0];losses=[v for v in values if v<0]
        return dict(n=n,wins=len(wins),losses=len(losses),flat=n-len(wins)-len(losses),
                    win_rate=len(wins)/n if n else None,
                    expectancy_bps=sum(values)/n if n else None,
                    profit_factor=sum(wins)/-sum(losses) if losses else None,
                    average_win_bps=sum(wins)/len(wins) if wins else None,
                    average_loss_bps=sum(losses)/len(losses) if losses else None,
                    net_sum_bps=sum(values) if n else None)
    groups={}
    for kind in ("regime","direction","utc_bucket"):
        grouped={}
        for row,v in filled:
            if kind=="regime":key=row[3].get("regime") or "UNKNOWN"
            elif kind=="direction":key="BUY" if row[3]["action"]==1 else "SELL"
            else:
                hour=row[1].hour
                key="00–08 UTC" if hour<8 else "08–16 UTC" if hour<16 else "16–24 UTC"
            grouped.setdefault(key,[]).append(v)
        groups[kind]={k:metrics(v) for k,v in sorted(grouped.items())}
    return dict(origins=len(rows),active_setups=sum(r[3].get("action") in (-1,1) for r in rows),
                selected=len(selected),pending=counts["pending"],unresolved=counts["unresolved"],
                no_fill=counts["no_fill"],filled=counts["filled"],
                metrics=metrics([v for _,v in filled]),groups=groups,
                max_drawdown_bps=drawdown if filled else None,
                longest_loss_streak=worst_streak if filled else None,
                curve=curve,first_origin=rows[-1][0].isoformat() if rows else None,
                last_origin=rows[0][0].isoformat() if rows else None)
