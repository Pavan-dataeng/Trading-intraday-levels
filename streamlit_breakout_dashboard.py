# streamlit_breakout_dashboard.py
"""
Streamlit dashboard for candle breakout scanner.
"""
import streamlit as st
import pandas as pd
from candles_breakout_scanner import scan_candle_breakouts

def main():
    st.title("Candle Breakout Scanner Dashboard")
    uploaded_file = st.file_uploader("Upload OHLCV CSV", type=["csv"])
    if uploaded_file:
        df = pd.read_csv(uploaded_file)
        st.write("Data Preview:", df.head())
        data = df.to_dict('records')
        breakouts = scan_candle_breakouts(data)
        st.write(f"Breakouts at indices: {breakouts}")
        breakout_df = df.iloc[breakouts]
        st.write("Breakout Candles:", breakout_df)

if __name__ == "__main__":
    main()
