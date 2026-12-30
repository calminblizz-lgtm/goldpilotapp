# GoldPilot
Gold (XAUUSD) basket bot for MT5, controlled from your phone.

## Setup (Windows PC or Windows VPS)
1. Install MetaTrader 5 and Python. Turn on "Algo Trading" in MT5.
2. Download this repo, then run `pip install -r requirements.txt`
3. Run `python app.py` and note the PIN.
4. On your phone open `http://PC-IP:5000` (same Wi-Fi, or Tailscale). Do not expose this port to the internet: it is plain HTTP.
5. In the browser menu choose "Add to Home screen".
6. Enter the PIN, connect a **demo** account, press Start.

## Settings (environment variables)
SYMBOL, LOT (0.01), MAX_TRADES (3), BASKET_TP (3), BASKET_SL (3), DAILY_LOSS (10), PIN, ALLOW_LIVE (0).

## Notes
- Entry rule: EMA 9/21 trend plus candle direction on M5. It is not proven profitable.
- The trend score is the EMA gap compared with recent candle size. It is not AI.
- The daily limit counts from midnight in broker server time.
- Stops can slip in fast markets.
