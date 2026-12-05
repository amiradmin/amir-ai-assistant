import tempfile
from pathlib import Path
import streamlit as st
from assistant.mt5_import import read_m1, save_datasets

st.title("Data Management")
st.caption("Import native MT5 XAUUSD M1 history. Historical files remain separate from live SQLite.")
uploaded=st.file_uploader("MT5 M1 CSV or TSV",type=["csv","tsv"])
zone=st.text_input("Confirmed broker timezone (IANA name or fixed offset, e.g. +02:00)",value="")
st.warning("MT5 export timestamps are broker-local. Confirm historical DST rules before import; do not assume UTC. Aggregation uses UTC boundaries, excludes incomplete buckets, and uses maximum minute spread.")
confirmed=st.checkbox("I confirm this is closed XAUUSD M1 history and the timezone is correct for the full period.")
if st.button("Validate and generate datasets",disabled=not(uploaded and zone and confirmed)):
    try:
        with st.spinner("Validating and aggregating history..."):
            with tempfile.TemporaryDirectory() as folder:
                p=Path(folder)/"source.csv"
                p.write_bytes(uploaded.getvalue())
                d=read_m1(p,zone)
            counts=save_datasets(d)
        st.success("Datasets saved to data/raw. Existing same-name files replaced.")
        st.json(counts)
        st.write("UTC range:",str(d.time.min()),str(d.time.max()))
    except Exception as e:
        st.error(str(e))
st.subheader("Saved datasets")
for p in sorted(Path("data/raw").glob("XAUUSD_*.csv")):
    st.write(p.name, f"{p.stat().st_size/1e6:.2f} MB")
