"""V12 research ledger diagnostics, with non-overlapping hypothetical outcomes."""
from collections import Counter
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection

def summarize(rows):
    counts=Counter(v[6]["status"] for v in rows if v[6] is not None)
    # Reserve the entire scheduled window for each selected active setup,
    # including no-fill and unresolved cases; selection never uses its outcome.
    selected=[];until=None
    for v in sorted(rows,key=lambda v:v[0]):
        if not v[5]["action"]:continue
        if until is not None and v[3]<until:continue
        selected.append(v);until=v[4]
    known=[v[6] for v in selected if v[6] is not None and v[6]["net_bps"] is not None]
    fills=[o for o in known if "entry" in o]
    return dict(recorded_origins=len(rows),pending=sum(v[6] is None for v in rows),
        setups=sum(bool(v[5]["action"]) for v in rows),outcomes=dict(counts),
        nonoverlap=dict(selected=len(selected),known=len(known),filled=len(fills),
          unresolved=sum(v[6] is None or v[6]["net_bps"] is None for v in selected),
          positive_rate=sum(o["net_bps"]>0 for o in fills)/len(fills) if fills else None,
          mean_net_bps_per_fill=sum(o["net_bps"] for o in fills)/len(fills) if fills else None,
          mean_net_bps_per_known_setup=sum(o["net_bps"] for o in known)/len(known) if known else None))

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V12 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(table,)).fetchone()[0] for table in
            ("kalman_online_v12_setup","kalman_online_v12_monitor","kalman_rl_forward_v1")):
            return Response({"status":"WAITING_FOR_WORKER","cohorts":{}})
        monitor=conn.execute("SELECT checked_at,payload FROM kalman_online_v12_monitor WHERE id=1").fetchone()
        keyrow=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
        key=keyrow[0] if keyrow else None
        result={}
        for cohort in ("CORE","RIDGE_MATCHED"):
            rows=conn.execute("""SELECT origin,issued_at,artifact_id,entry_at,target_at,setup,outcome
                FROM kalman_online_v12_setup WHERE artifact_id=%s AND cohort=%s
                ORDER BY origin DESC LIMIT 2000""",(key,cohort)).fetchall() if key else []
            def item(v):
                return dict(origin=v[0].isoformat(),issued_at=v[1].isoformat(),artifact_id=v[2],
                    entry_at=v[3].isoformat(),target_at=v[4].isoformat(),setup=v[5],outcome=v[6])
            result[cohort]={**summarize(rows),"latest":item(rows[0]) if rows else None,
                            "recent":[item(v) for v in rows[:20]]}
    return Response(dict(status="RESEARCH_ONLY",timeframe="M15",artifact_id=key,cohorts=result,
        monitor=dict(monitor[1],checked_at=monitor[0].isoformat()) if monitor else None,
        note="Only +75-minute V11 decisions. Hypothetical entry at next M15 open if within zone, otherwise no fill. Four complete verified candles; both barriers in one candle use conservative stop bound, adverse stop gaps use open. Unresolved data excluded from return metrics and counted separately. Nonoverlap reserves full scheduled windows. Assumed 2 bps costs; no live quotes, fills, leverage or automatic execution. Latest artifact, up to 2000 setups per cohort."))
