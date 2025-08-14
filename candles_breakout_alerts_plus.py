# candles_breakout_alerts_plus.py
"""
Scanner with alerts, CSV export, and optional Google Drive/Sheets integration.
"""

import csv
import argparse
import yfinance as yf
import time

def scan_candle_breakouts(data):
    breakouts = []
    for i in range(1, len(data)):
        prev = data[i-1]
        curr = data[i]
        if curr['Close'] > prev['High']:
            breakouts.append(i)
    return breakouts

def send_alert(ticker, index, candle):
    print(f"Breakout detected for {ticker} at index {index}: {candle}")

def export_to_csv(filename, breakout_rows):
    with open(filename, 'w', newline='') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=['Ticker', 'Date', 'Open', 'High', 'Low', 'Close', 'Volume'])
        writer.writeheader()
        for row in breakout_rows:
            writer.writerow(row)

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
    parser = argparse.ArgumentParser(description="Candle Breakout Alerts Plus")
    parser.add_argument('--file', type=str, required=True, help='File with tickers')
    parser.add_argument('--period', type=str, default='30d', help='Period for historical data')
    parser.add_argument('--interval', type=str, default='5m', help='Interval for historical data')
    parser.add_argument('--watch', type=int, default=0, help='Seconds to watch for new data (0 for single run)')
    parser.add_argument('--csv', type=str, help='CSV file to export results')
    args = parser.parse_args()

    with open(args.file, 'r') as f:
        tickers = [line.strip() for line in f if line.strip()]

    breakout_rows = []
    def process():
        for ticker in tickers:
            print(f"Scanning {ticker}...")
            df = fetch_ohlcv(ticker, args.period, args.interval)
            required_cols = ['Open', 'High', 'Low', 'Close', 'Volume']
            missing = [col for col in required_cols if col not in df.columns]
            if missing:
                print(f"Ticker {ticker} missing columns: {missing}. Skipping.")
                continue
            data = df[required_cols].to_dict('records')
            breakouts = scan_candle_breakouts(data)
            for idx in breakouts:
                candle = data[idx]
                row = {
                    'Ticker': ticker,
                    'Date': df.iloc[idx]['Date'] if 'Date' in df.columns else df.index[idx],
                    'Open': candle['Open'],
                    'High': candle['High'],
                    'Low': candle['Low'],
                    'Close': candle['Close'],
                    'Volume': candle['Volume']
                }
                breakout_rows.append(row)
                send_alert(ticker, idx, candle)

    if args.watch > 0:
        print(f"Watching for {args.watch} seconds...")
        end_time = time.time() + args.watch
        while time.time() < end_time:
            breakout_rows.clear()
            process()
            if args.csv:
                export_to_csv(args.csv, breakout_rows)
            time.sleep(60)  # Check every minute
    else:
        process()
        if args.csv:
            export_to_csv(args.csv, breakout_rows)

if __name__ == "__main__":
    main()
