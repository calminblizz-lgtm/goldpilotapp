#!/usr/bin/env python3
"""Termux tuner for GoldPilot: replays the EA rules on recent M5 gold candles and serves the best settings."""
import asyncio, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import websockets

URL = "wss://api.derivws.com/trading/v1/options/ws/public"
SPREAD = 0.30          # gold price units; set to what your chart shows
USD_PER_MOVE = 3.0     # 3 trades x 0.01 lot: a 1.00 move = 3 USD
WANTED = 6000          # M5 candles to test on
latest = {"text": "0,22,3,3", "at": 0}

async def fetch():
    """The server limits each reply, so walk backwards in batches."""
    bars, end = {}, "latest"
    async with websockets.connect(URL, max_size=None) as ws:
        for _ in range(20):
            await ws.send(json.dumps({"ticks_history": "frxXAUUSD", "style": "candles",
                                      "granularity": 300, "count": 1000, "end": end}))
            r = json.loads(await asyncio.wait_for(ws.recv(), 30))
            if "error" in r:
                if bars:
                    break
                raise RuntimeError(r["error"]["message"])
            before = len(bars)
            for c in r.get("candles", []):
                bars[int(c["epoch"])] = (int(c["epoch"]), float(c["open"]), float(c["high"]),
                                         float(c["low"]), float(c["close"]))
            if len(bars) >= WANTED or len(bars) == before:
                break
            end = str(min(bars) - 1)
    return [bars[k] for k in sorted(bars)][:-1]   # drop the unfinished candle

def ema(values, n):
    out, k = [values[0]], 2 / (n + 1)
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out

def signals(bars):
    """Returns (index, direction, adx) for each candle where the EA's direction rules agree."""
    close = [b[4] for b in bars]
    fast, slow = ema(close, 9), ema(close, 21)
    pdi, mdi = [0.0], [0.0]
    for p, b in zip(bars, bars[1:]):
        up, down = max(b[2] - p[2], 0), max(p[3] - b[3], 0)
        up, down = (up if up > down else 0), (down if down > up else 0)
        tr = max(b[2] - b[3], abs(b[2] - p[4]), abs(b[3] - p[4]))
        pdi.append(100 * up / tr if tr else 0)
        mdi.append(100 * down / tr if tr else 0)
    pdi, mdi = ema(pdi, 14), ema(mdi, 14)
    adx = ema([100 * abs(p - m) / (p + m) if p + m else 0 for p, m in zip(pdi, mdi)], 14)
    hours = {}
    for b in bars:
        hours[b[0] // 3600] = b[4]
    keys, hc = list(hours), list(hours.values())
    he, j, out = ema(hc, 50), 0, []
    for i, b in enumerate(bars):
        while j < len(keys) and keys[j] < (b[0] + 300) // 3600:
            j += 1
        if j < 60:
            continue
        c, e, prev = hc[j - 1], he[j - 1], he[j - 2]
        if fast[i] > slow[i] and b[4] > b[1] and pdi[i] > mdi[i] and c > e > prev:
            out.append((i, 1, adx[i]))
        elif fast[i] < slow[i] and b[4] < b[1] and mdi[i] > pdi[i] and c < e < prev:
            out.append((i, -1, adx[i]))
    return out

def test(bars, sigs, lo, hi, min_adx, tp, sl):
    """Simulates one basket at a time. If TP and SL fall in the same candle, counts the loss."""
    net, wins, count, free = 0.0, 0, 0, lo
    for i, side, adx in sigs:
        if i < free or i + 1 >= hi or adx < min_adx:
            continue
        entry = bars[i + 1][1] + (SPREAD if side > 0 else 0)
        for k in range(i + 1, hi):
            _, _, high, low, _ = bars[k]
            if side > 0:
                lost, won = low <= entry - sl / USD_PER_MOVE, high >= entry + tp / USD_PER_MOVE
            else:
                lost = high + SPREAD >= entry + sl / USD_PER_MOVE
                won = low + SPREAD <= entry - tp / USD_PER_MOVE
            if lost or won:
                net += -sl if lost else tp
                wins += not lost
                count += 1
                free = k + 1
                break
        else:
            break
    return net, wins, count

def tune(bars):
    sigs, cut = signals(bars), int(len(bars) * 0.7)
    best = None
    for a in (18, 22, 26, 30, 35):
        for tp in (2, 3, 4, 6):
            for sl in (1.5, 2, 3):
                net, _, n = test(bars, sigs, 0, cut, a, tp, sl)
                if n >= 20 and (best is None or net > best[0]):
                    best = (net, a, tp, sl)
    if not best:
        return "0,22,3,3", f"Too few trades to judge from {len(bars)} candles: pausing"
    _, a, tp, sl = best
    net, wins, n = test(bars, sigs, cut, len(bars), a, tp, sl)   # candles the search never saw
    ok = best[0] > 0 and net > 0 and n >= 8
    note = (f"{len(bars)} candles | ADX {a} TP {tp} SL {sl} | train {best[0]:.1f} USD | "
            f"check {net:.1f} USD, {n} trades, win {100 * wins / max(n, 1):.0f}% | {'TRADE' if ok else 'PAUSE'}")
    return f"{int(ok)},{a},{tp},{sl}", note

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        fresh = time.time() - latest["at"] < 7200
        body = (latest["text"] if fresh else "0,22,3,3").encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass

def main():
    server = ThreadingHTTPServer(("127.0.0.1", 8765), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while True:
        try:
            text, note = tune(asyncio.run(fetch()))
            latest.update(text=text, at=time.time())
            wait = 3600
        except Exception as e:
            note, wait = f"Error: {e}", 60
        print(time.strftime("%H:%M"), note, flush=True)
        time.sleep(wait)

if __name__ == "__main__":
    main()
