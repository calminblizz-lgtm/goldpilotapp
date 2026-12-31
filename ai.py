#!/usr/bin/env python3
"""Claude advisor for GoldPilot. Run instead of tuner.py (same port, tuner.py must be in the same folder).

Claude may only allow trading when the tuner's own test also passes.
"""
import asyncio, json, os, re, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
import tuner

KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("MODEL", "claude-haiku-5-5")
EVERY = 900   # seconds between questions; each one costs API credit

SYSTEM = ("You are a cautious risk reviewer for a demo gold (XAUUSD) M5 basket bot. "
          "Entries follow EMA 9/21, DI and H1 EMA50 rules; you decide whether conditions suit them now. "
          "Prefer pausing when unsure. Reply with JSON only: "
          '{"trade": true or false, "adx": 18-35, "tp": 2-6, "sl": 1-3, "reason": "one short sentence"}')

def ask(prompt):
    body = json.dumps({"model": MODEL, "max_tokens": 1000, "system": SYSTEM,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"API {e.code}: {e.read().decode()[:200]}")
    text = "".join(b.get("text", "") for b in reply["content"] if b["type"] == "text")
    return json.loads(re.search(r"\{.*\}", text, re.S).group(0))

def decide():
    bars = asyncio.run(tuner.fetch())
    test_text, test_note = tuner.tune(bars)
    candles = "\n".join(f"{o:.2f},{h:.2f},{l:.2f},{c:.2f}" for _, o, h, l, c in bars[-60:])
    d = ask(f"Backtest: {test_note}\nLast 60 M5 candles (open,high,low,close), oldest first:\n{candles}")
    trade = d["trade"] is True and test_text.startswith("1,")
    adx = max(18.0, min(35.0, float(d["adx"])))
    tp = max(2.0, min(6.0, float(d["tp"])))
    sl = max(1.0, min(3.0, float(d["sl"])))
    note = f"{'TRADE' if trade else 'PAUSE'} | {test_note}\n      Claude: {d.get('reason', '')}"
    return f"{int(trade)},{adx},{tp},{sl}", note

def main():
    if not KEY:
        raise SystemExit("Set ANTHROPIC_API_KEY first")
    server = ThreadingHTTPServer(("127.0.0.1", 8765), tuner.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while True:
        try:
            text, note = decide()
            tuner.latest.update(text=text, at=time.time())
        except Exception as e:
            tuner.latest.update(text="0,22,3,3", at=time.time())
            note = f"PAUSE | Error: {e}"
        print(time.strftime("%H:%M"), note, flush=True)
        time.sleep(EVERY)

if __name__ == "__main__":
    main()
