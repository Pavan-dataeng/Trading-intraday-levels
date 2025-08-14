#!/usr/bin/env python3
# intraday_targets_and_charts.py
# Builds a table of current price + ATR-based stops/targets (long & short)
# and saves a candlestick chart per ticker. Defaults: 1h candles over 3 months.

import argparse, os
import pandas as pd
import numpy as np
import yfinance as yf
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

DEFAULT_TICKERS = ["JPM","SPY","QQQ","TSLA","NFLX","AMZN","VNET","NVDA"]
DEFAULT_PERIOD = "3mo"   # history window
DEFAULT_INTERVAL = "1h"  # candle size
ATR_WINDOW = 14

def atr(df, window=ATR_WINDOW):
    h,l,c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(window, min_periods=window).mean()

def fetch(ticker, period, interval):
    hist = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)
    return hist[["Open","High","Low","Close","Volume"]].dropna()

def levels_from_close(close, a):
    # ATR-based levels (educational defaults)
    long_sl  = round(close - 1.5*a, 2)
    long_tp1 = round(close + 1.0*a, 2)
    long_tp2 = round(close + 2.0*a, 2)
    short_sl  = round(close + 1.5*a, 2)
    short_tp1 = round(close - 1.0*a, 2)
    short_tp2 = round(close - 2.0*a, 2)
    return long_sl, long_tp1, long_tp2, short_sl, short_tp1, short_tp2

def plot_candles(df, ticker, outdir, title_suffix="1h (3mo)"):
    os.makedirs(outdir, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11,4))
    x = np.arange(len(df))
    for i, (_, row) in enumerate(df.iterrows()):
        o,h,l,c = row["Open"], row["High"], row["Low"], row["Close"]
        ax.plot([i, i], [l, h])  # wick
        lower = min(o, c)
        height = abs(c - o)
        rect = Rectangle((i - 0.3, lower), 0.6, height if height != 0 else 0.01)
        ax.add_patch(rect)
    ax.set_title(f"{ticker} — {title_suffix}")
    ax.set_xlim(-1, len(df)+1)
    ax.set_xlabel("Candle #")
    ax.set_ylabel("Price")
    fig.tight_layout()
    fig.savefig(os.path.join(outdir, f"{ticker}.png"), dpi=150)
    plt.close(fig)

def load_tickers(args):
    if args.tickers:
        return [t.upper() for t in args.tickers]
    if args.file:
        with open(args.file) as f:
            return [ln.strip().upper() for ln in f if ln.strip()]
    return DEFAULT_TICKERS

def main():
    ap = argparse.ArgumentParser(description="ATR targets/SL + candlestick charts (intraday)")
    ap.add_argument("--tickers", nargs="*", help="Tickers (space-separated).")
    ap.add_argument("--file", type=str, help="File with tickers (one per line).")
    ap.add_argument("--period", type=str, default=DEFAULT_PERIOD, help="History (e.g., 3mo, 6mo).")
    ap.add_argument("--interval", type=str, default=DEFAULT_INTERVAL, help="Candle size (e.g., 1h, 4h, 1d).")
    ap.add_argument("--outcsv", type=str, default="intraday_levels.csv", help="CSV output file.")
    ap.add_argument("--charts", type=str, default="charts", help="Folder to save candlestick charts.")
    args = ap.parse_args()

    tickers = load_tickers(args)
    rows = []
    for t in tickers:
        try:
            df = fetch(t, args.period, args.interval)
            if df.empty or len(df) < ATR_WINDOW + 5:
                print(f"[skip] {t}: not enough data")
                continue
            a = float(atr(df, ATR_WINDOW).iloc[-1])
            last_close = float(df["Close"].iloc[-1])
            long_sl, long_tp1, long_tp2, short_sl, short_tp1, short_tp2 = levels_from_close(last_close, a)
            rows.append({
                "Ticker": t,
                "DateTime": df.index[-1].isoformat(),
                "Close": round(last_close, 2),
                "ATR14": round(a, 2),
                "Long_Stop": long_sl,
                "Long_TP1": long_tp1,
                "Long_TP2": long_tp2,
                "Short_Stop": short_sl,
                "Short_TP1": short_tp1,
                "Short_TP2": short_tp2
            })
            # save chart
            plot_candles(df.tail(180), t, args.charts, title_suffix=f"{args.interval} ({args.period})")
        except Exception as e:
            print(f"[error] {t}: {e}")

    if not rows:
        print("No rows generated. Try a different watchlist/period/interval.")
        return

    out = pd.DataFrame(rows).sort_values("Ticker")
    out.to_csv(args.outcsv, index=False)
    print(f"\nSaved table to {args.outcsv}")
    print(f"Saved charts to {args.charts}/")
    print("\nPreview:\n", out.to_string(index=False))

if __name__ == "__main__":
    main()
