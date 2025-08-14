#!/usr/bin/env python3
# breakout_starter.py
# Minimal breakout scanner with volume+trend confirmation and simple candle tags.
# Defaults: daily candles, last 12 months, your watchlist.

import argparse, numpy as np, pandas as pd
import yfinance as yf

# ======== Friendly defaults (tweak here) ========
DEFAULT_TICKERS = ["JPM","SPY","QQQ","TSLA","NFLX","AMZN","VNET","NVDA"]
PERIOD   = "1y"   # history window
INTERVAL = "1d"   # candle size
LOOKBACK = 20     # breakout high/low lookback
VOLWIN   = 20     # volume SMA window
VOLMULT  = 1.2    # volume > avg * VOLMULT (1.2 = friendlier)
FAST_MA  = 20     # trend filter fast MA
SLOW_MA  = 50     # trend filter slow MA
RSI_BULL = (40, 75)  # allow mildly overbought to catch momentum
RSI_BEAR = (25, 60)  # allow mildly oversold
MIN_PRICE = 2.0
MIN_AVG_VOL = 300_000

# ============== Indicators & helpers ==============
def sma(s, w): return s.rolling(w, min_periods=w).mean()
def ema(s, w): return s.ewm(span=w, adjust=False).mean()

def rsi(series, window=14):
    d = series.diff()
    up = d.clip(lower=0); dn = -d.clip(upper=0)
    rs = up.ewm(alpha=1/window, adjust=False).mean() / dn.ewm(alpha=1/window, adjust=False).mean().replace(0, np.nan)
    return (100 - 100/(1+rs)).fillna(50)

def atr(df, window=14):
    h,l,c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    return tr.rolling(window, min_periods=window).mean()

def candle_tags(df):
    o,h,l,c = df["Open"], df["High"], df["Low"], df["Close"]
    rng = h-l; body = (c-o).abs()
    bull = c>o; bear = o>c
    upper = h - c.where(bull, o)
    lower = (o.where(bull, c)) - l
    doji = body <= rng*0.1
    po, pc = o.shift(), c.shift()
    bull_engulf = (po>pc) & (c>po) & (o<pc)
    bear_engulf = (pc>po) & (c<po) & (o>pc)
    hammer = (lower >= 2*body) & (upper <= body) & bull
    shooting = (upper >= 2*body) & (lower <= body) & bear
    return pd.DataFrame({
        "doji": doji,
        "bull_engulf": bull_engulf,
        "bear_engulf": bear_engulf,
        "hammer": hammer,
        "shooting_star": shooting
    }, index=df.index)

def liquid_enough(df):
    if df.empty: return False
    last = df["Close"].iloc[-1]
    avgv = df["Volume"].tail(VOLWIN).mean()
    return (last >= MIN_PRICE) and (avgv >= MIN_AVG_VOL)

# ============== Core logic ==============
def scan_ticker(t):
    hist = yf.Ticker(t).history(period=PERIOD, interval=INTERVAL, auto_adjust=False)
    if hist.empty: return None
    df = hist[["Open","High","Low","Close","Volume"]].dropna()
    if len(df) < max(LOOKBACK, SLOW_MA) + 5: return None
    if not liquid_enough(df): return None

    hiN = df["High"].rolling(LOOKBACK, min_periods=LOOKBACK).max()
    loN = df["Low"].rolling(LOOKBACK,  min_periods=LOOKBACK).min()
    vavg = sma(df["Volume"], VOLWIN)
    fast = sma(df["Close"], FAST_MA)
    slow = sma(df["Close"], SLOW_MA)
    r = rsi(df["Close"], 14)
    pats = candle_tags(df)

    bull_ok = (df["Close"] > hiN.shift(1)) & (df["Volume"] > vavg * VOLMULT) & (fast > slow) & r.between(*RSI_BULL)
    bear_ok = (df["Close"] < loN.shift(1)) & (df["Volume"] > vavg * VOLMULT) & (fast < slow) & r.between(*RSI_BEAR)

    # allow any of these patterns (plus doji) as soft confirmation
    bull_pat = pats["bull_engulf"] | pats["hammer"] | pats["doji"]
    bear_pat = pats["bear_engulf"] | pats["shooting_star"] | pats["doji"]

    sig = "NONE"
    if bool((bull_ok & bull_pat).iloc[-1]): sig = "BULLISH_BREAKOUT"
    if bool((bear_ok & bear_pat).iloc[-1]): sig = "BEARISH_BREAKOUT"

    a = atr(df, 14).iloc[-1]
    close = round(df["Close"].iloc[-1], 2)
    row = {
        "ticker": t,
        "date": df.index[-1].date(),
        "signal": sig,
        "close": close,
        "rsi": round(r.iloc[-1], 1),
        "ma20": round(fast.iloc[-1], 2) if pd.notna(fast.iloc[-1]) else None,
        "ma50": round(slow.iloc[-1], 2) if pd.notna(slow.iloc[-1]) else None,
        "vol": int(df["Volume"].iloc[-1]),
        "vol_avg20": int(vavg.iloc[-1]) if pd.notna(vavg.iloc[-1]) else None,
        "stop_bull": round(close - a*1.5, 2) if pd.notna(a) else None,
        "tgt1_bull": round(close + a*1.0, 2) if pd.notna(a) else None,
        "tgt2_bull": round(close + a*2.0, 2) if pd.notna(a) else None,
        "stop_bear": round(close + a*1.5, 2) if pd.notna(a) else None,
        "tgt1_bear": round(close - a*1.0, 2) if pd.notna(a) else None,
        "tgt2_bear": round(close - a*2.0, 2) if pd.notna(a) else None,
        "patterns": ",".join([k for k,v in pats.iloc[-1].items() if bool(v)])
    }
    return row

def main():
    ap = argparse.ArgumentParser(description="Simple breakout scanner (daily)")
    ap.add_argument("--tickers", nargs="*", help="Override tickers, e.g. --tickers AAPL MSFT")
    args = ap.parse_args()
    tickers = args.tickers if args.tickers else DEFAULT_TICKERS
    rows = []
    for t in tickers:
        try:
            r = scan_ticker(t)
            if r: rows.append(r)
        except Exception as e:
            print(f"{t}: {e}")
    if not rows:
        print("No signals (try more liquid names or relax filters).")
        return
    df = pd.DataFrame(rows).sort_values(["signal","ticker"], ascending=[False, True])
    cols = ["ticker","date","signal","close","rsi","ma20","ma50","vol","vol_avg20","stop_bull","tgt1_bull","tgt2_bull","stop_bear","tgt1_bear","tgt2_bear","patterns"]
    print(df[cols].to_string(index=False))

if __name__ == "__main__":
    main()
