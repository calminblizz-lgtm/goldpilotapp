import asyncio, os, threading, time
from http.server import ThreadingHTTPServer
import tuner
import dash

tuner.MEMORY = os.path.join(os.environ["HOME"], "tuner_memory.json")
server = None
halt = threading.Event()

def work(stop_flag):
    while not stop_flag.is_set():
        try:
            text, _ = tuner.tune(asyncio.run(tuner.fetch()))
            if stop_flag.is_set():
                return
            tuner.latest.update(text=text, at=time.time())
            wait = 3600
        except Exception as e:
            dash.now["state"] = f"Error: {e}"
            wait = 60
        stop_flag.wait(wait)

def start():
    global server, halt
    if server:
        return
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
