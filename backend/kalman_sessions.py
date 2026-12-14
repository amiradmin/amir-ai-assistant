"""Load reviewed and observed broker closure evidence; never infer missing bars."""
import os
from assistant.data_repair.session_calendar import load_calendar
from assistant.kalman_sessions import closure_policy

def session_gap(conn):
    records=[]
    try:
        records.extend(load_calendar(os.getenv("DATA_REPAIR_SESSION_EVIDENCE")).records)
    except (OSError,ValueError,KeyError,TypeError):
        return closure_policy([])
    if conn.execute("SELECT to_regclass('recovery_verified_closures')").fetchone()[0]:
        records.extend((a,b,"closed") for a,b in conn.execute(
            "SELECT start_at,end_at FROM recovery_verified_closures"))
    return closure_policy([(a.timestamp(),b.timestamp(),state) for a,b,state in records])
