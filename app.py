"""Offline-first research dashboard. Not financial advice or execution."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Amir AI Assistant", page_icon="📈", layout="wide")
st.title("Amir AI Trading Assistant")
st.caption("Research only · XAUUSD · M15 · No order execution")
st.warning("No validated trading signals are available. This app does not connect to a broker or place orders.")

tab1, tab2 = st.tabs(["Overview", "Research report"])
with tab1:
    st.subheader("Phase 1: Historical market data")
    uploaded = st.file_uploader("Inspect a local historical M15 CSV", type=["csv"])
    if uploaded is not None:
        try:
            from assistant.data import load_candles
            # Streamlit's uploader holds bytes; inspect via temp file without
            # retaining secrets or importing data into model training.
            import tempfile
            with tempfile.TemporaryDirectory() as folder:
                location = Path(folder) / "uploaded.csv"
                location.write_bytes(uploaded.getvalue())
                data = load_candles(location)
            st.success(f"Validated {len(data):,} rows.")
            st.line_chart(data.set_index("time")["close"])
            st.dataframe(data.tail(20), use_container_width=True)
        except Exception as exc:
            st.error(f"Invalid dataset: {exc}")
with tab2:
    path = Path("artifacts/direction-v1/report.json")
    if path.exists():
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            st.json(report)
        except Exception as exc:
            st.error(f"Cannot read report: {exc}")
    else:
        st.info("No trained model report yet. Run the offline training command in README.md.")
