import asyncio, os, threading, time
from http.server import ThreadingHTTPServer
import tuner
import dash

tuner.MEMORY = os.path.join(os.environ["HOME"], "tuner_memory.json")
TARGET = 0.80   # stop searching at this win rate, if the settings also make money
server = None
locked = None
halt = threading.Event()

def check(bars, key):
    sigs, cut = tuner.signals(bars), int(len(bars) * 0.7)
    net, wins, n = tuner.test(bars, sigs, cut, len(bars), *key)
    return n >= 8 and net > 0 and wins / n >= TARGET, net, wins, n

def decide(bars):
    global locked
    if locked:
        good, net, wins, n = check(bars, locked)
        if good:
            note = f"TARGET HELD | win {100 * wins / n:.0f}% of {n} trades, {net:.1f} USD"
            dash.now["state"] = "80% reached: search stopped, rechecking hourly"
            dash.runs.insert(0, time.strftime("%H:%M  ") + note)
            del dash.runs[24:]
            return "1,{},{},{}".format(*locked)
        locked = None
    text, _ = tuner.tune(bars)
    ok, adx, tp, sl = text.split(",")
    key = (float(adx), float(tp), float(sl))
    if ok == "1" and check(bars, key)[0]:
        locked = key
        dash.now["state"] = "80% reached: search stopped, rechecking hourly"
    return text

def work(stop_flag):
    while not stop_flag.is_set():
        try:
            text = decide(asyncio.run(tuner.fetch()))
            if stop_flag.is_set():
                return
            tuner.latest.update(text=text, at=time.time())
            wait = 3600
        except Exception as e:
            dash.now["state"] = f"Error: {e}"
            wait = 60
        stop_flag.wait(wait)

def start():
    global server, halt, locked
    if server:
        return
    locked = None
    halt = threading.Event()
    tuner.latest.update(text="0,22,3,3", at=time.time())
    server = ThreadingHTTPServer(("127.0.0.1", 8765), tuner.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=work, args=(halt,), daemon=True).start()

def stop():
    global server
    halt.set()
    if server:
        server.shutdown()
        server.server_close()
        server = None
