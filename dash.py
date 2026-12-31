#!/usr/bin/env python3
"""Tuner with a live dashboard. Run instead of tuner.py (tuner.py must be in the same folder)."""
import json, math, time
import tuner

tried, runs = {}, []
now = {"state": "Starting", "price": []}
real_score, real_tune = tuner.score, tuner.tune

def score(bars, sigs, cut, key):
    value = real_score(bars, sigs, cut, key)
    tried[key] = value
    return value

def tune(bars):
    tried.clear()
    now.update(state="Testing settings", price=[b[4] for b in bars[-288:]])
    text, note = real_tune(bars)
    now["state"] = "Waiting for the next hourly run"
    runs.insert(0, time.strftime("%H:%M  ") + note)
    del runs[24:]
    return text, note

PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GoldPilot Tuner</title>
<style>
body{font-family:system-ui,sans-serif;background:#0e1726;color:#e8eef7;max-width:520px;margin:auto;padding:14px}
section{background:#18243a;border-radius:12px;padding:12px;margin:10px 0}
#mode{font-size:32px;font-weight:700}table{width:100%;border-collapse:collapse;text-align:right}td,th{padding:4px}
svg{width:100%;height:90px}p{margin:6px 0}
</style>
<h2>GoldPilot Tuner</h2>
<section><div id="mode">...</div><p id="state"></p><p id="set"></p></section>
<section><b>Gold, last 288 candles</b> <span id="last"></span><svg viewBox="0 0 100 100" preserveAspectRatio="none"><polyline id="line" fill="none" stroke="#e6b84a" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg></section>
<section><b>Best settings tried</b> <span id="count"></span><table id="top"></table></section>
<section><b>Run history</b><div id="runs"></div></section>
<script>
const $=id=>document.getElementById(id);
async function load(){
  try{
    const d=await (await fetch('/data')).json();
    const [ok,adx,tp,sl]=d.settings.split(',');
    $('mode').textContent=d.runs.length?(ok=='1'?'TRADE':'PAUSE'):'WORKING';
    $('mode').style.color=ok=='1'?'#3ddc97':'#ff8a8a';
    $('state').textContent=d.state;
    $('set').textContent=`ADX ${adx} \u00b7 TP ${tp} \u00b7 SL ${sl}`;
    $('count').textContent=`(${d.count} tested)`;
    $('top').innerHTML='<tr><th>ADX</th><th>TP</th><th>SL</th><th>Score</th></tr>'+d.top.map(r=>'<tr>'+r.map(v=>`<td>${Number(v).toFixed(1)}</td>`).join('')+'</tr>').join('');
    $('runs').replaceChildren(...d.runs.map(t=>Object.assign(document.createElement('p'),{textContent:t})));
    if(d.price.length>1){
      const lo=Math.min(...d.price),hi=Math.max(...d.price);
      $('line').setAttribute('points',d.price.map((p,i)=>`${i/(d.price.length-1)*100},${95-(p-lo)/(hi-lo||1)*90}`).join(' '));
      $('last').textContent=d.price.at(-1).toFixed(2);
    }
  }catch(e){$('state').textContent='Tuner is not reachable'}
}
load();setInterval(load,3000);
</script>"""

class Dash(tuner.Handler):
    def do_GET(self):
        if self.path == "/view":
            self.reply(PAGE, "text/html; charset=utf-8")
        elif self.path == "/data":
            good = [(k, v) for k, v in list(tried.items()) if math.isfinite(v)]
            good.sort(key=lambda kv: kv[1], reverse=True)
            self.reply(json.dumps({"state": now["state"], "price": now["price"], "runs": runs,
                                   "settings": tuner.latest["text"], "count": len(tried),
                                   "top": [[*k, v] for k, v in good[:10]]}), "application/json")
        else:
            super().do_GET()   # the EA reads its settings here

    def reply(self, text, kind):
        body = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

tuner.score, tuner.tune, tuner.Handler = score, tune, Dash

if __name__ == "__main__":
    print("Dashboard: http://127.0.0.1:8765/view")
    tuner.main()
