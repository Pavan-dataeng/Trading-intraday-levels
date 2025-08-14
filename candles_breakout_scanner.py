# candles_breakout_scanner.py
"""
Basic scanner for candle breakout patterns with CLI support.
"""

import argparse
import csv
import yfinance as yf
import pandas as pd

def scan_candle_breakouts(data):
    breakouts = []
    for i in range(1, len(data)):
        prev = data[i-1]
        curr = data[i]
        if curr['Close'] > prev['High']:
            breakouts.append(i)
    return breakouts

def fetch_ohlcv(ticker, period, interval):
    df = yf.download(ticker, period=period, interval=interval)
    df = df.reset_index()
    # Flatten tuple columns to their first element (e.g., ('Close', 'JPM') -> 'Close')
    new_columns = []
    for col in df.columns:
        if isinstance(col, tuple):
            new_columns.append(str(col[0]).title())
        else:
            new_columns.append(str(col).title())
    df.columns = new_columns
    return df

def main():
    parser = argparse.ArgumentParser(description="Candle Breakout Scanner")
    parser.add_argument('--file', type=str, required=True, help='File with tickers')
    parser.add_argument('--period', type=str, default='6mo', help='Period for historical data')
    parser.add_argument('--interval', type=str, default='1d', help='Interval for historical data')
    parser.add_argument('--export', type=str, help='CSV file to export results')
    args = parser.parse_args()

    with open(args.file, 'r') as f:
        tickers = [line.strip() for line in f if line.strip()]

    results = []
    required_cols = ['Open', 'High', 'Low', 'Close', 'Volume']
    for ticker in tickers:
        print(f"Scanning {ticker}...")
        df = fetch_ohlcv(ticker, args.period, args.interval)
        print(f"Columns for {ticker} after renaming: {list(df.columns)}")
        missing = [col for col in required_cols if col not in df.columns]
        if missing:
            print(f"Ticker {ticker} missing columns: {missing}. Skipping.")
            continue
        try:
            data = df[required_cols].to_dict('records')
        except Exception as e:
            print(f"Error extracting required columns for {ticker}: {e}. Skipping.")
            continue
        breakouts = scan_candle_breakouts(data)
        for idx in breakouts:
            candle = data[idx]
            results.append({
                'Ticker': ticker,
                'Date': df.iloc[idx]['Date'] if 'Date' in df.columns else df.index[idx],
                'Open': candle['Open'],
                'High': candle['High'],
                'Low': candle['Low'],
                'Close': candle['Close'],
                'Volume': candle['Volume']
            })

    if args.export:
        with open(args.export, 'w', newline='') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=['Ticker', 'Date', 'Open', 'High', 'Low', 'Close', 'Volume'])
            writer.writeheader()
            for row in results:
                writer.writerow(row)
        print(f"Results exported to {args.export}")
    else:
        for row in results:
            print(row)

if __name__ == "__main__":
    main()
