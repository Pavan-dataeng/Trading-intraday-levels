#!/usr/bin/env python3
"""
daily_breakout_summary.py

Scans a list of tickers (daily candles) and sends a once-per-day summary:
- For each ticker: LONG or SHORT if a breakout is detected, with ATR-based targets & stops.
- If no breakout, it marks "NONE".
- Sends the summary via Slack and/or Telegram and/or Email if you set env vars.
- Also writes a CSV snapshot (optional).

Install deps once:
    pip install yfinance pandas numpy requests

Run example:
    python daily_breakout_summary.py --file tickers.txt --period 1y --csv daily_summary.csv
"""

import os, argparse, numpy as np, pandas as pd, requests
import yfinance as yf
from datetime import datetime

# ----- Settings you can tweak -----
LOOKBACK = 20        # N-day breakout window
VOLWIN   = 20        # volume SMA window
VOLMULT  = 1.3       # volume confirmation: vol > avg_vol * VOLMULT
FAST_MA  = 20        # trend filter fast
SLOW_MA  = 50        # trend filter slow
RSI_BULL = (40, 75)  # RSI window for bullish
RSI_BEAR = (25, 60)  # RSI window for bearish
ATR_MULT_STOP = 1.5  # stop distance (in ATR)
MIN_PRICE = 2.0
MIN_AVG_VOL = 300_000

# ----- Indicators & helpers -----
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

# ----- Core logic -----
def scan_one(t):
    hist = yf.Ticker(t).history(period="1y", interval="1d", auto_adjust=False)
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

    bull_pat = pats["bull_engulf"] | pats["hammer"] | pats["doji"]
    bear_pat = pats["bear_engulf"] | pats["shooting_star"] | pats["doji"]

    signal = "NONE"
    if bool((bull_ok & bull_pat).iloc[-1]): signal = "LONG"
    if bool((bear_ok & bear_pat).iloc[-1]): signal = "SHORT"

    a = atr(df, 14).iloc[-1]
    last = round(df["Close"].iloc[-1], 2)
    row = {
        "ticker": t,
        "date": df.index[-1].date().isoformat(),
        "signal": signal,
        "close": last,
        "rsi": round(r.iloc[-1], 1),
        "ma20": round(fast.iloc[-1], 2) if pd.notna(fast.iloc[-1]) else None,
        "ma50": round(slow.iloc[-1], 2) if pd.notna(slow.iloc[-1]) else None,
        "vol": int(df["Volume"].iloc[-1]),
        "vol_avg20": int(vavg.iloc[-1]) if pd.notna(vavg.iloc[-1]) else None,
        "patterns": ",".join([k for k,v in pats.iloc[-1].items() if bool(v)]),
        # ATR-based plan
        "entry": last,
        "stop": round(last - a*ATR_MULT_STOP, 2) if signal=="LONG" and pd.notna(a) else (round(last + a*ATR_MULT_STOP, 2) if signal=="SHORT" and pd.notna(a) else None),
        "tgt1": round(last + a*1.0, 2) if signal=="LONG" and pd.notna(a) else (round(last - a*1.0, 2) if signal=="SHORT" and pd.notna(a) else None),
        "tgt2": round(last + a*2.0, 2) if signal=="LONG" and pd.notna(a) else (round(last - a*2.0, 2) if signal=="SHORT" and pd.notna(a) else None),
    }
    return row

# ----- Notifications -----
def send_slack(text: str):
    url = os.getenv("SLACK_WEBHOOK_URL", "")
    if not url: return
    try: requests.post(url, json={"text": text}, timeout=10)
    except Exception as e: print(f"[Slack]{e}")

def send_telegram(text: str):
    token = os.getenv("TG_BOT_TOKEN")
    chat  = os.getenv("TG_CHAT_ID")
    if not token or not chat: return
    api = f"https://api.telegram.org/bot{token}/sendMessage"
    try: requests.post(api, data={"chat_id": chat, "text": text}, timeout=10)
    except Exception as e: print(f"[Telegram]{e}")

def send_email(subject: str, body: str):
    host = os.getenv("EMAIL_HOST")
    port = int(os.getenv("EMAIL_PORT","587"))
    user = os.getenv("EMAIL_USER"); pwd = os.getenv("EMAIL_PASS")
    to   = os.getenv("EMAIL_TO")
    if not (host and user and pwd and to): return
    import smtplib
    from email.mime.text import MIMEText
    msg = MIMEText(body, "plain"); msg["Subject"]=subject; msg["From"]=user; msg["To"]=to
    try:
        with smtplib.SMTP(host, port, timeout=15) as s:
            s.starttls(); s.login(user, pwd); s.sendmail(user, [to], msg.as_string())
    except Exception as e:
        print(f"[Email]{e}")

def notify(title: str, body: str):
    print(body)             # console
    send_slack(f"*{title}*\n{body}")
    send_telegram(f"{title}\n{body}")
    send_email(title, body)

# ----- CLI -----
def parse_args():
    ap = argparse.ArgumentParser(description="Daily breakout summary (LONG/SHORT with targets/stops)")
    ap.add_argument("--tickers", nargs="*", help="Tickers (space-separated)")
    ap.add_argument("--file", type=str, help="File with tickers (one per line)")
    ap.add_argument("--period", type=str, default="1y", help="History window (default 1y)")
    ap.add_argument("--csv", type=str, default="", help="Optional CSV to append the daily snapshot")
    return ap.parse_args()

def load_tickers(args):
    t = args.tickers or []
    if args.file:
        try:
            with open(args.file) as f:
                t += [ln.strip() for ln in f if ln.strip()]
        except Exception as e:
            print(f"[tickers file] {e}")
    return sorted(set([x.upper() for x in t if x]))

def main():
    args = parse_args()
    # period is baked in scan_one (1y). You can wire args.period if you want.
    tickers = load_tickers(args)
    if not tickers:
        # default to your list
        tickers = ["JPM","SPY","QQQ","TSLA","NFLX","AMZN","VNET","NVDA"]

    rows = []
    for t in tickers:
        try:
            r = scan_one(t)
            if r: rows.append(r)
        except Exception as e:
            print(f"{t}: {e}")

    if not rows:
        notify("Daily Breakout Summary", "No data or all names failed liquidity checks.")
        return

    # optional CSV logging
    if args.csv:
        df = pd.DataFrame(rows)
        write_header = not os.path.exists(args.csv)
        df.to_csv(args.csv, mode="a", index=False, header=write_header)

    # Build the message
    today = datetime.now().strftime("%Y-%m-%d")
    longs = [r for r in rows if r["signal"]=="LONG"]
    shorts= [r for r in rows if r["signal"]=="SHORT"]
    none  = [r for r in rows if r["signal"]=="NONE"]

    def fmt(r):
        plan = ""
        if r["signal"] in ("LONG","SHORT"):
            plan = f" | entry {r['entry']}, stop {r['stop']}, tp {r['tgt1']}/{r['tgt2']}"
        return f"{r['ticker']}: {r['signal']} @ {r['close']} (RSI {r['rsi']}, vol {r['vol']:,} vs avg {r.get('vol_avg20',0):,}){plan}"

    lines = []
    if longs:
        lines.append("LONG candidates:")
        lines += [fmt(r) for r in longs]
        lines.append("")
    if shorts:
        lines.append("SHORT candidates:")
        lines += [fmt(r) for r in shorts]
        lines.append("")
    if none:
        lines.append("No-breakout today:")
        lines += [f"{r['ticker']}: NONE" for r in none]

    body = f"Daily Breakout Summary ({today})\n" + "\n".join(lines)
    notify("Daily Breakout Summary", body)

if __name__ == "__main__":
    main()
