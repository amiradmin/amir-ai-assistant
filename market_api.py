"""Local-only closed-bar ingestion. No broker commands."""
import os
import secrets
import sqlite3
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, model_validator
from typing import Literal

app = FastAPI(title="Amir read-only market collector")
DB = Path("data/live.sqlite3")

class Bar(BaseModel):
    symbol: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,32}$")
    timeframe: Literal["M1","M5","M15","H1"]
    time: int = Field(gt=0)
    open: float = Field(gt=0,allow_inf_nan=False)
    high: float = Field(gt=0,allow_inf_nan=False)
    low: float = Field(gt=0,allow_inf_nan=False)
    close: float = Field(gt=0,allow_inf_nan=False)
    tick_volume: int = Field(ge=0)
    spread: int = Field(ge=0)
    @model_validator(mode="after")
    def bounds(self):
        if self.high < max(self.open,self.close,self.low) or self.low > min(self.open,self.close):
            raise ValueError("Invalid OHLC")
        return self

@app.post("/bars")
def ingest(bars: list[Bar], x_collector_token: str = Header(default="")):
    token = os.environ.get("AMIR_COLLECTOR_TOKEN","")
    if not token or not secrets.compare_digest(token,x_collector_token):
        raise HTTPException(401,"Unauthorized")
    if not 1 <= len(bars) <= 1000:
        raise HTTPException(422,"Batch must contain 1-1000 bars")
    DB.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(DB,timeout=10) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS bars (
        symbol TEXT, timeframe TEXT, time INTEGER, open REAL, high REAL, low REAL,
        close REAL, tick_volume INTEGER, spread INTEGER,
        PRIMARY KEY(symbol,timeframe,time))""")
        db.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?)",
            [tuple(getattr(b,k) for k in ("symbol","timeframe","time","open","high","low","close","tick_volume","spread")) for b in bars])
    return {"accepted":len(bars)}
