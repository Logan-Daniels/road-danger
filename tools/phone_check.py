"""Phone check of the road danger dashboard: the biggest cities (by the size of their map files) on a 390 px phone screen
with the CPU slowed four times, in light and dark mode: seconds until the dashboard is ready, the JavaScript heap
afterwards, and whether the page scrolls sideways. Run against the live site after changes to the dashboard.

    ~/Documents/GitHub/vancouver-land/.venv/bin/python tools/phone_check.py [https://logan-daniels.com] > logs/phone.log
"""
import json, subprocess, sys, time, urllib.request
from pathlib import Path
import websocket

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://logan-daniels.com").rstrip("/") + "/projects/road-danger/"
WEB = Path(__file__).resolve().parents[1] / "data" / "web"
CH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
size = lambda s: sum(f.stat().st_size for f in (WEB / s).glob("*.json*")) + sum(f.stat().st_size for f in (WEB / s).glob("*.geojson"))
cities = sorted((c["slug"] for c in json.loads((WEB / "cities.json").read_text())["cities"] if c["map"]), key=size, reverse=True)[:6]
proc = subprocess.Popen([CH, "--headless=new", "--remote-debugging-port=9338", "--user-data-dir=/tmp/cdp-rd-phone", "about:blank"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        try:
            ws_url = next(p["webSocketDebuggerUrl"] for p in json.load(urllib.request.urlopen("http://127.0.0.1:9338/json/list")) if p["type"] == "page"); break
        except Exception:
            time.sleep(0.2)
    ws = websocket.create_connection(ws_url, timeout=180, suppress_origin=True)
    n = [0]
    def call(method, **params):
        n[0] += 1
        ws.send(json.dumps({"id": n[0], "method": method, "params": params}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == n[0]:
                return m.get("result", {})
    js = lambda e: call("Runtime.evaluate", expression=e, returnByValue=True, awaitPromise=True).get("result", {}).get("value")
    call("Runtime.enable"); call("Page.enable"); call("Performance.enable"); call("Network.enable"); call("HeapProfiler.enable")
    call("Network.setCacheDisabled", cacheDisabled=True)
    call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=3, mobile=True)
    call("Emulation.setCPUThrottlingRate", rate=4)
    for scheme in ("light", "dark"):
        call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
        for slug in cities:
            call("Page.navigate", url="about:blank")  # a fresh page each time, so nothing is left from the city before
            time.sleep(1)
            call("HeapProfiler.collectGarbage")
            t0 = time.time()
            call("Page.navigate", url=f"{BASE}?city={slug}")
            while time.time() - t0 < 120:
                time.sleep(0.5)
                ready = js(f"location.search.includes('city={slug}') && (document.querySelectorAll('#rdd-trend path').length >= 2) && "
                           "!(document.getElementById('rdd-headline') || {textContent: 'Loading'}).textContent.startsWith('Loading')")
                if ready:
                    break
            secs = time.time() - t0
            heap = next((m["value"] for m in call("Performance.getMetrics").get("metrics", []) if m["name"] == "JSHeapUsedSize"), 0) / 1e6
            wide = js("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1")
            print(f"{scheme:5s} {slug:14s} ready in {secs:5.1f} s, JS heap {heap:6.1f} MB, map files {size(slug) / 1e6:4.1f} MB"
                  f"{', SCROLLS SIDEWAYS' if wide else ''}", flush=True)
finally:
    proc.terminate()
