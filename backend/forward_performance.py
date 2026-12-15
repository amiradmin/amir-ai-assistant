"""Read-only V14 performance endpoint; no trading or model promotion."""
from rest_framework.decorators import api_view
from rest_framework.response import Response
from assistant.timescale_store import connection
from assistant.forward_performance import summarize

@api_view(["GET"])
def performance(request):
    if request.query_params.get("timeframe","M15")!="M15":
        return Response({"detail":"V14 supports M15 only"},status=422)
    with connection() as conn:
        if not all(conn.execute("SELECT to_regclass(%s)",(table,)).fetchone()[0] for table in
                   ("kalman_online_v12_setup","kalman_rl_forward_v1")):
            return Response(dict(status="WAITING_FOR_WORKER",artifact_id=None,cohorts={}))
        cutoff=conn.execute("SELECT clock_timestamp()").fetchone()[0]
        row=conn.execute("SELECT artifact_id FROM kalman_rl_forward_v1 ORDER BY origin DESC LIMIT 1").fetchone()
        key=row[0] if row else None
        cohorts={}
        for cohort in ("CORE","RIDGE_MATCHED"):
            rows=conn.execute("""SELECT origin,entry_at,target_at,setup,
                CASE WHEN evaluated_at<=%s AND target_at<=%s THEN outcome ELSE NULL END,evaluated_at
                FROM kalman_online_v12_setup WHERE artifact_id=%s AND cohort=%s AND issued_at<=%s
                ORDER BY origin DESC LIMIT 2000""",(cutoff,cutoff,key,cohort,cutoff)).fetchall() if key else []
            cohorts[cohort]=summarize(rows)
    return Response(dict(status="RESEARCH_ONLY",artifact_id=key,checked_at=cutoff.isoformat(),cohorts=cohorts,
        note="Latest recorded artifact only; up to 2000 origins per cohort. Nonoverlap selection reserves full scheduled windows before outcomes are considered. Returns are V12 hypothetical net bps with assumed 2 bps costs, not account returns. Cumulative bps and drawdown use additive equal-notional trade returns, not compounded equity. Unresolved and pending outcomes excluded and counted. UTC buckets are fixed descriptive intervals, not exchange sessions. No automatic promotion."))
