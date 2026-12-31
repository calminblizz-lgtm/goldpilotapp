#!/usr/bin/env python3
"""Claude-driven tuner for GoldPilot. Run instead of tuner.py (same port, tuner.py must be in the same folder)."""
import asyncio, json, os, re, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer
import tuner

KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MODEL = os.getenv("MODEL", "claude-sonnet-5-6")
EVERY = 3600   # seconds between tuning runs; each run makes 3 paid API calls
ROUNDS = 3

SYSTEM = ("You tune a demo gold (XAUUSD) M5 basket bot. Each round, study the test results and propose "
          "up to 5 new settings to try. Look for stable regions, not lucky single results. "
          'Reply with JSON only: {"try": [[adx, tp, sl]], "reason": "one short sentence"} '
          "with adx 18-35, tp 2-6, sl 1-3.")

def ask(prompt):
    body = json.dumps({"model": MODEL, "max_tokens": 8000, "system": SYSTEM,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"API {e.code}: {e.read().decode()[:200]}")
    text = "".join(b.get("text", "") for b in reply["content"] if b["type"] == "text")
    return json.loads(re.search(r"\{.*\}", text, re.S).group(0))

def clamp(x, lo, hi):
    return max(lo, min(hi, float(x)))

def decide():
    bars = asyncio.run(tuner.fetch())
    sigs, cut = tuner.signals(bars), int(len(bars) * 0.7)
    results, reason = {}, ""

    def run(adx, tp, sl):
        key = (clamp(adx, 18, 35), clamp(tp, 2, 6), clamp(sl, 1, 3))
        net, wins, n = tuner.test(bars, sigs, 0, cut, *key)
        results[key] = (net, wins, n)

    for start in ((22, 3, 3), (26, 4, 2), (30, 6, 3)):
        run(*start)
    for _ in range(ROUNDS):
        table = "\n".join(f"adx {a} tp {t} sl {s}: net {r[0]:.1f}, wins {r[1]}/{r[2]}"
                          for (a, t, s), r in results.items())
        d = ask("Results on training candles:\n" + table)
        reason = d.get("reason", "")
        for item in d["try"][:5]:
            run(*item)

    usable = [k for k in results if results[k][2] >= 20]
    if not usable:
        return "0,22,3,3", "PAUSE | too few trades to judge"
    best = max(usable, key=lambda k: results[k][0])
    net, wins, n = tuner.test(bars, sigs, cut, len(bars), *best)   # candles Claude never saw
    trade = results[best][0] > 0 and net > 0 and n >= 8
    note = (f"{'TRADE' if trade else 'PAUSE'} | {len(results)} settings tried | ADX {best[0]} TP {best[1]} "
            f"SL {best[2]} | train {results[best][0]:.1f} | check {net:.1f} USD, {n} trades\n      Claude: {reason}")
    return f"{int(trade)},{best[0]},{best[1]},{best[2]}", note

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
