"""
Run:  python scripts/perf_views_browser.py   (needs Google Chrome; set CHROME_PATH if it is elsewhere)

Real-browser timing of every page: live FastAPI server on a throw-away DB copy + headless Chrome. For each view it dispatches the navigation the way a click
does and reports, from the moment of the click to the moment the new page is in the DOM and painted: wall time, script / style-recalc / layout time
(Chrome's Performance.getMetrics deltas), the DOM size and the page-body size. Use it to see which pages are heavy before and after a change.
It only reads: it changes nothing in the project data (the DB is a copy).
"""
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)
from _miniws import connect

os.environ.setdefault("STARAPP_FAKE_TODAY", "2026-12-05")
tmp = tempfile.mkdtemp(prefix="starapp_perf_")
DB = os.path.join(tmp, "starapp.db")
shutil.copy(os.path.join(ROOT, "data", "starapp.db"), DB)
PORT, CPORT = 8141, 9381
env = dict(os.environ, DATABASE_URL=DB, STARAPP_DB_PATH=DB, STARAPP_HOT_RELOAD="false", STARAPP_DEMO_MODE="true", DEBUG="false")
server = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
                          cwd=ROOT, env=env, stdout=open(os.path.join(tmp, "server.log"), "w"), stderr=subprocess.STDOUT)
for _ in range(80):
    try:
        urllib.request.urlopen("http://127.0.0.1:%d/api/health" % PORT, timeout=1)
        break
    except Exception:
        time.sleep(0.5)
chrome = os.environ.get("CHROME_PATH") or next((p for p in (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") if os.path.exists(p)), "chrome")
proc = subprocess.Popen([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--remote-debugging-port=%d" % CPORT,
                         "--user-data-dir=" + os.path.join(tmp, "prof"), "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
rows = []
try:
    ws_url = None
    for _ in range(60):
        try:
            tabs = json.load(urllib.request.urlopen("http://127.0.0.1:%d/json" % CPORT))
            ws_url = [t for t in tabs if t.get("type") == "page"][0]["webSocketDebuggerUrl"]
            break
        except Exception:
            time.sleep(0.5)
    ws = connect(ws_url)
    seq = [0]

    def call(method, **params):
        seq[0] += 1
        ws.send(json.dumps({"id": seq[0], "method": method, "params": params}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == seq[0]:
                return msg.get("result", {})

    def js(expr):
        return call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True).get("result", {}).get("value")

    def metrics():
        return {m["name"]: m["value"] for m in call("Performance.getMetrics").get("metrics", [])}

    call("Runtime.enable"); call("Page.enable"); call("Performance.enable")
    call("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
    call("Page.navigate", url="http://127.0.0.1:%d/" % PORT)
    for _ in range(60):
        if js("!!(window.StarAppBridge && window.StarAppBridge.dispatchAction)"):
            break
        time.sleep(0.5)
    time.sleep(1.5)
    if os.environ.get("PERF_CSS"):                        # try a CSS idea without editing the project: PERF_CSS="selector{...}" python scripts/perf_views_browser.py
        js("(function(){var s=document.createElement('style');s.textContent=%s;document.head.appendChild(s)})()" % json.dumps(os.environ["PERF_CSS"]))

    MEASURE = """(async function(action, payload){
      const body = () => document.getElementById('starapp-page-body');
      const before = body() ? body().innerHTML.length : 0;
      const t0 = performance.now();
      window.StarAppBridge.dispatchAction(action, payload);
      let last = -1, stable = 0, tChange = null;
      for (let i = 0; i < 400; i++) {                       // poll every frame until the page body has changed and then stopped changing
        await new Promise(r => requestAnimationFrame(r));
        const len = body() ? body().innerHTML.length : 0;
        if (tChange === null && len !== before) tChange = performance.now();
        if (len === last) { stable++; } else { stable = 0; last = len; }
        if (tChange !== null && stable >= 6) break;
        if (tChange === null && performance.now() - t0 > 2500) break;
      }
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      return {change: tChange === null ? -1 : Math.round(tChange - t0), total: Math.round(performance.now() - t0),
              dom: document.getElementsByTagName('*').length, body: body() ? Math.round(body().innerHTML.length / 1024) : 0};
    })"""

    def measure(action, payload):
        m0 = metrics()
        r = js("(%s)(%s, %s)" % (MEASURE, json.dumps(action), json.dumps(payload))) or {}
        m1 = metrics()
        d = lambda k: round((m1.get(k, 0) - m0.get(k, 0)) * 1000)
        return dict(r, script=d("ScriptDuration"), style=d("RecalcStyleDuration"), layout=d("LayoutDuration"))

    sys.path.insert(0, ROOT)
    from starapp.app import StarAppController
    G = sorted(StarAppController._GUARDIAN_VIEWS - {"g_review_detail", "g_mapping_badge_detail"})
    C = sorted(StarAppController._COSMONAUT_VIEWS - {"c_badge_detail", "c_project", "c_badge_review", "c_assessment_detail"})
    for uid, nav, views, label in (("guardian_1", "nav_guardian", G, "Guardian"), ("m_b2_1", "nav_cosmonaut", C, "Cosmonaut B2")):
        js("window.StarAppBridge.dispatchAction('select_demo_account', %s)" % json.dumps(uid))
        time.sleep(1.2)
        other = views[0]
        for v in views:
            js("window.StarAppBridge.dispatchAction(%s, %s)" % (json.dumps(nav), json.dumps(other if other != v else views[-1])))
            time.sleep(0.5)
            samples = [measure(nav, v)]
            time.sleep(0.2)
            samples.append(measure(nav, other if other != v else views[-1])) if False else None
            rows.append((label, v, samples[0]))
            time.sleep(0.3)
    print("%-13s %-24s %6s %6s %6s %6s %6s %7s %6s" % ("portal", "view", "click>DOM", "total", "script", "style", "layout", "DOM els", "pageKB"))
    for label, v, s in sorted(rows, key=lambda r: -r[2].get("total", 0)):
        print("%-13s %-24s %9s %6s %6s %6s %6s %7s %6s" % (label, v, s.get("change"), s.get("total"), s.get("script"), s.get("style"), s.get("layout"), s.get("dom"), s.get("body")))
finally:
    try:
        proc.terminate()
    except Exception:
        pass
    server.terminate()
