import sqlite3
from pathlib import Path
import pandas as pd
import streamlit as st
from assistant.market_intelligence import indicators
from assistant.data import load_candles
import tempfile

st.title("Market Intelligence — research only")
st.caption("Closed M15 bars; experimental indicators, not trade signals.")
uploaded=st.file_uploader("Historical M15 CSV",type=["csv"])
try:
    if uploaded:
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"bars.csv"
            p.write_bytes(uploaded.getvalue())
            bars=load_candles(p)
    elif Path("data/live.sqlite3").exists():
        with sqlite3.connect("data/live.sqlite3") as db:
            symbols=pd.read_sql_query("SELECT DISTINCT symbol FROM bars WHERE timeframe='M15'",db)
            if symbols.empty:
                st.stop()
            symbol=st.selectbox("Symbol",symbols.symbol.tolist())
            bars=pd.read_sql_query("SELECT * FROM bars WHERE timeframe='M15' AND symbol=? ORDER BY time",db,params=(symbol,))
        bars["time"]=pd.to_datetime(bars.time,unit="s",utc=True)
    else:
        st.info("Upload CSV or start the local collector.")
        st.stop()
    d=indicators(bars).set_index("time")
    st.line_chart(d.close)
    st.line_chart(d[["hurst_128","hurst_256","hurst_512"]])
    st.line_chart(d[["spearman","autocorrelation_1"]])
    st.dataframe(d.tail(10))
    st.caption("Gaps reset indicators; missing values mean unavailable. No live trading authority.")
except Exception as exc:
    st.error(str(exc))
