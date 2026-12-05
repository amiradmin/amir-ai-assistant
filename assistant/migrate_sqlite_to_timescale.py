import argparse,sqlite3
from pathlib import Path
from .timescale_store import connection,init_schema,upsert_bars,FIELDS
def migrate(path):
    if not path.is_file():
        raise FileNotFoundError(path)
    total=0
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db, connection() as pg:
        init_schema(pg)
        cur=db.execute("SELECT "+",".join(FIELDS)+" FROM bars ORDER BY time")
        while batch:=cur.fetchmany(500):
            total+=upsert_bars(pg,[dict(zip(FIELDS,r)) for r in batch])
        return total
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--sqlite",type=Path,default=Path("data/live.sqlite3"))
    print("Migrated",migrate(p.parse_args().sqlite),"bars")
