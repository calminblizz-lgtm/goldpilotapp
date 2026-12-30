"""GoldPilot: gold basket bot for MT5 with a phone control page. Runs on Windows next to the MT5 terminal."""
import os, secrets, threading, time
from flask import Flask, jsonify, request, send_file
import MetaTrader5 as mt5

SYMBOL = os.getenv("SYMBOL", "XAUUSDm")
LOT = float(os.getenv("LOT", "0.01"))
MAX_TRADES = int(os.getenv("MAX_TRADES", "3"))
BASKET_TP = float(os.getenv("BASKET_TP", "3"))
BASKET_SL = float(os.getenv("BASKET_SL", "3"))
DAILY_LOSS = float(os.getenv("DAILY_LOSS", "10"))
ALLOW_LIVE = os.getenv("ALLOW_LIVE", "0") == "1"
PIN = os.getenv("PIN") or secrets.token_hex(4)
MAGIC = 772026

app = Flask(__name__)
lock = threading.Lock()
state = {"connected": False, "running": False, "msg": "Not connected", "day_pnl": 0.0, "score": 0, "account": ""}

def ema(values, n):
    k, e = 2 / (n + 1), values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e

def signal():
    """EMA 9/21 trend plus last closed M5 candle. Also sets a 0-100 trend strength score."""
    bars = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_M5, 1, 100)
    if bars is None or len(bars) < 30:
        return None
    closes = [float(b["close"]) for b in bars]
    fast, slow, last = ema(closes, 9), ema(closes, 21), bars[-1]
    avg_range = sum(float(b["high"] - b["low"]) for b in bars[-14:]) / 14
    state["score"] = min(100, int(abs(fast - slow) / avg_range * 100)) if avg_range else 0
    if fast > slow and last["close"] > last["open"]:
        return "buy"
    if fast < slow and last["close"] < last["open"]:
        return "sell"
    return None

def mine():
    return [p for p in (mt5.positions_get(symbol=SYMBOL) or []) if p.magic == MAGIC]

def send(side, volume, position=None):
    tick = mt5.symbol_info_tick(SYMBOL)
    info = mt5.symbol_info(SYMBOL)
    req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": SYMBOL, "volume": volume,
           "type": mt5.ORDER_TYPE_BUY if side == "buy" else mt5.ORDER_TYPE_SELL,
           "price": tick.ask if side == "buy" else tick.bid, "deviation": 30, "magic": MAGIC,
           "type_filling": mt5.ORDER_FILLING_FOK if info.filling_mode & 1 else mt5.ORDER_FILLING_IOC}
    if position:
        req["position"] = position
    else:
        # Broker-side stop, so a trade stays protected if the PC or internet drops.
        d = BASKET_SL / MAX_TRADES / (info.trade_tick_value * volume) * info.trade_tick_size
        d = max(d, info.trade_stops_level * info.point)
        req["sl"] = round(req["price"] - d if side == "buy" else req["price"] + d, info.digits)
    r = mt5.order_send(req)
    ok = r is not None and r.retcode == mt5.TRADE_RETCODE_DONE
    if not ok:
        state["msg"] = f"Order rejected: {r.comment if r else mt5.last_error()}"
    return ok

def close_all():
    for p in mine():
        send("sell" if p.type == mt5.POSITION_TYPE_BUY else "buy", p.volume, p.ticket)

def today_pnl():
    now = time.time()
    start = now - now % 86400
    deals = mt5.history_deals_get(int(start) - 86400, int(now) + 86400) or []
    return sum(d.profit + d.swap + d.commission for d in deals if d.magic == MAGIC and d.time >= start)

def step():
    positions = mine()
    floating = sum(p.profit + p.swap for p in positions)
    state["day_pnl"] = today_pnl() + floating
    if state["day_pnl"] <= -DAILY_LOSS:
        close_all()
        state.update(running=False, msg="Daily loss limit reached. Bot stopped.")
    elif positions:
        if floating >= BASKET_TP or floating <= -BASKET_SL:
            close_all()
            state["msg"] = f"Basket closed at {floating:.2f}"
        else:
            state["msg"] = f"Managing {len(positions)} trades"
    elif state["running"] and time.time() >= state.get("next", 0):
        side = signal()
        state["msg"] = "Scanning the market"
        if side:
            price = mt5.symbol_info_tick(SYMBOL).ask
            kind = mt5.ORDER_TYPE_BUY if side == "buy" else mt5.ORDER_TYPE_SELL
            for _ in range(MAX_TRADES):
                need = mt5.order_calc_margin(kind, SYMBOL, LOT, price)
                if need is None or need > mt5.account_info().margin_free * 0.5 or not send(side, LOT):
                    break
            state["next"] = time.time() + 60

def loop():
    while True:
        try:
            with lock:
                if state["connected"]:
                    step()
        except Exception as e:
            state["msg"] = f"Error: {e}"
        time.sleep(1)

@app.before_request
def check_pin():
    if request.path.startswith("/api/") and not secrets.compare_digest(request.headers.get("X-Pin", "").encode(), PIN.encode()):
        return jsonify(error="Wrong PIN"), 401

@app.get("/")
def home():
    return send_file("index.html")

@app.post("/api/connect")
def connect():
    d = request.get_json()
    with lock:
        state.update(connected=False, running=False)
        if not mt5.initialize() or not mt5.login(int(d["login"]), password=d["password"], server=d["server"]):
            return jsonify(error=f"Login failed: {mt5.last_error()}"), 400
        demo = mt5.account_info().trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO
        if not demo and not ALLOW_LIVE:
            mt5.shutdown()
            return jsonify(error="Live account blocked. Set ALLOW_LIVE=1 after demo testing."), 400
        if not mt5.symbol_select(SYMBOL, True):
            return jsonify(error=f"Symbol {SYMBOL} not found"), 400
        state.update(connected=True, msg="Bot is stopped", account="Demo" if demo else "Live")
    return jsonify(ok=True)

@app.post("/api/<action>")
def control(action):
    with lock:
        if not state["connected"]:
            return jsonify(error="Connect first"), 400
        if action == "start":
            state.update(running=True, msg="Scanning the market")
        elif action == "stop":
            state.update(running=False, msg="Bot is stopped. Open trades are still managed.")
        elif action == "close":
            state.update(running=False, msg="Closing all trades")
            close_all()
        elif action == "remove":
            if mine():
                return jsonify(error="Close all trades first"), 400
            mt5.shutdown()
            state.update(connected=False, running=False, msg="Not connected", account="")
        else:
            return jsonify(error="Unknown action"), 404
    return jsonify(ok=True)

@app.get("/api/status")
def status():
    with lock:
        out = dict(state)
        if state["connected"]:
            a = mt5.account_info()
            out.update(balance=a.balance, equity=a.equity, trades=len(mine()))
    return jsonify(out)

if __name__ == "__main__":
    print("PIN:", PIN)
    threading.Thread(target=loop, daemon=True).start()
    app.run(host="0.0.0.0", port=5000)
