"""Offline, atomic historical import. Stop API and EA before apply."""
import argparse,csv,math,sqlite3
from pathlib import Path
from datetime import datetime,timezone,timedelta
from .timescale_store import connection,FIELDS,TIMEFRAMES

SYMBOL="XAUUSD_l"
PRICE=("open","high","low","close")
def read_row(r,tf):
    t=datetime.fromisoformat(r["time"])
    if t.utcoffset()!=timedelta(0) or t.second or t.microsecond:
        raise ValueError("Expected UTC minute timestamp")
    p=tuple(float(r[k]) for k in PRICE)
    if not all(math.isfinite(x) and x>0 for x in p) or p[1]<max(p) or p[2]>min(p):
        raise ValueError("Invalid OHLC")
    v,s=float(r["tick_volume"]),float(r["spread"])
    if not v.is_integer() or not s.is_integer() or not 0<=v<2**63 or not 0<=s<2**31:
        raise ValueError("Invalid volume/spread")
    return (SYMBOL,tf,t,*p,int(v),int(s))

def verify(ea,history):
    for tf in TIMEFRAMES[:-1]:
        rows=[r for r in ea if r[1]==tf]
        index={r[2]:r for r in history[tf]}
        pairs=[(r,index[r[2]]) for r in rows if r[2] in index]
        matches=sum(all(abs(a[i]-b[i])<0.011 for i in range(3,7)) for a,b in pairs)
        print(tf,"EA",len(rows),"overlap",len(pairs),"OHLC matches",matches,flush=True)
        if not rows or len(pairs)<max(30,len(rows)*0.8) or matches!=len(pairs):
            raise ValueError("Alignment gate failed: "+tf)

def run(apply=False):
    with sqlite3.connect(Path("data/live.sqlite3").resolve().as_uri()+"?mode=ro",uri=True) as db:
        raw=db.execute("SELECT "+",".join(FIELDS)+" FROM bars WHERE symbol=?",(SYMBOL,)).fetchall()
    if not raw:raise ValueError("No EA rows")
    ea=[]
    for r in raw:
        t=datetime.fromtimestamp(r[2],timezone.utc)
        if not datetime(2026,10,29,tzinfo=timezone.utc)<=t<datetime(2026,12,6,tzinfo=timezone.utc):
            raise ValueError("Outside verified winter correction window")
        ea.append((*r[:2],t-timedelta(hours=2),*r[3:]))
    history={}
    for tf in TIMEFRAMES:
        with open("data/raw/XAUUSD_"+tf+".csv",newline="") as f:
            rows=[read_row(r,tf) for r in csv.DictReader(f)]
        if not rows or any(a[2]>=b[2] for a,b in zip(rows,rows[1:])):
            raise ValueError("Unsorted or duplicate history "+tf)
        history[tf]=rows
        print(tf,"CSV",len(rows),flush=True)
    verify(ea,history)
    if not apply:
        print("Dry run passed; no database changes")
        return
    with connection() as conn:
        conn.execute("LOCK TABLE market_bars IN ACCESS EXCLUSIVE MODE")
        existing=conn.execute("SELECT symbol,timeframe,EXTRACT(EPOCH FROM time)::BIGINT,open,high,low,close,tick_volume,spread FROM market_bars").fetchall()
        if set(existing)!=set(raw):
            raise ValueError("Database differs from original SQLite snapshot; refusing replacement")
        conn.execute("CREATE TABLE market_bars_pre_utc_v1 AS SELECT * FROM market_bars")
        conn.execute("DELETE FROM market_bars")
        conn.execute("CREATE TEMP TABLE stage_bars (LIKE market_bars INCLUDING DEFAULTS) ON COMMIT DROP")
        with conn.cursor() as cur:
            with cur.copy("COPY stage_bars(symbol,timeframe,time,open,high,low,close,tick_volume,spread,source) FROM STDIN") as cp:
                for r in ea:cp.write_row((*r,"ea_corrected_utc"))
            cur.execute("INSERT INTO market_bars SELECT * FROM stage_bars")
            cur.execute("TRUNCATE stage_bars")
            for tf,rows in history.items():
                with cur.copy("COPY stage_bars(symbol,timeframe,time,open,high,low,close,tick_volume,spread,source) FROM STDIN") as cp:
                    for r in rows:cp.write_row((*r,"historical_csv"))
                cur.execute("INSERT INTO market_bars SELECT * FROM stage_bars ON CONFLICT(symbol,timeframe,time) DO NOTHING")
                print(tf,"historical inserted",cur.rowcount,flush=True)
                cur.execute("TRUNCATE stage_bars")
    print("Committed; original database snapshot retained")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--apply",action="store_true")
    run(p.parse_args().apply)
