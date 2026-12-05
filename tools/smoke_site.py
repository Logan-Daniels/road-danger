"""Smoke test of the road danger dashboard: opens /projects/road-danger/?city=<slug> for every city in headless Chrome
and checks that the headline reads as a sentence, the four key figures and the sub-line hold no NaN, undefined or null,
the map draws its areas in more than one colour (for cities with a map), the comparison trend draws both lines, and
nothing throws or logs an error. Prints one line per city and a total. Run after big changes, against the live site.

    ~/Documents/GitHub/vancouver-land/.venv/bin/python tools/smoke_site.py [https://logan-daniels.com] > logs/smoke.log
"""
import json, re, subprocess, sys, time, urllib.request
from pathlib import Path
import websocket

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://logan-daniels.com").rstrip("/") + "/projects/road-danger/"
CH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
cities = json.loads((Path(__file__).resolve().parents[1] / "data" / "web" / "cities.json").read_text())["cities"]
HEAD = re.compile(r"^About [\d.,]+ (people a year are|person a year is) killed on .+’s roads: [\d.]+ per 100,000 (workday population|residents), .+\.$"
                  r"|^About [\d.,]+ collisions a year kill someone on .+’s roads: [\d.]+ per 100,000 (workday population|residents), .+\.$")
BAD = re.compile(r"NaN|undefined|null|Infinity")
proc = subprocess.Popen([CH, "--headless=new", "--remote-debugging-port=9337", "--window-size=1280,900", "--user-data-dir=/tmp/cdp-rd-smoke",
                         "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        try:
            ws_url = next(p["webSocketDebuggerUrl"] for p in json.load(urllib.request.urlopen("http://127.0.0.1:9337/json/list")) if p["type"] == "page"); break
        except Exception:
            time.sleep(0.2)
    ws = websocket.create_connection(ws_url, timeout=120, suppress_origin=True)
    n, errs = [0], []
    def call(method, **params):
        n[0] += 1
        ws.send(json.dumps({"id": n[0], "method": method, "params": params}))
        while True:
            m = json.loads(ws.recv())
            if m.get("method") == "Runtime.exceptionThrown":
                errs.append("EXCEPTION " + json.dumps(m["params"]["exceptionDetails"].get("exception", {}).get("description", m["params"]["exceptionDetails"].get("text")))[:300])
            elif m.get("method") == "Runtime.consoleAPICalled" and m["params"]["type"] == "error":
                errs.append("ERROR " + " ".join(str(a.get("value", a.get("description", ""))) for a in m["params"]["args"])[:300])
            if m.get("id") == n[0]:
                return m.get("result", {})
    def js(expr):
        return call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True).get("result", {}).get("value")
    call("Runtime.enable"); call("Page.enable")
    call("Emulation.setDeviceMetricsOverride", width=1280, height=900, deviceScaleFactor=1, mobile=False)
    call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "light"}])
    fails, slow = 0, []
    for c in sorted(cities, key=lambda c: c["slug"]):
        slug, errs[:] = c["slug"], []
        t0 = time.time()
        call("Page.navigate", url=f"{BASE}?city={slug}")
        head = ""
        while time.time() - t0 < 90:
            time.sleep(0.8)
            head = js("(document.getElementById('rdd-headline') || {}).textContent || ''") or ""
            ready = js("document.querySelectorAll('#rdd-trend path').length") or 0
            if head and not head.startswith("Loading") and ready >= 2:
                break
        secs = time.time() - t0
        time.sleep(0.6)
        r = js("""(() => { const paths = [...document.querySelectorAll('.leaflet-overlay-pane path')];
                 return { paths: paths.length, fills: new Set(paths.map((p) => p.getAttribute('fill'))).size,
                          kpis: [...document.querySelectorAll('.rdd-kv')].map((e) => e.textContent), sub: document.getElementById('rdd-sub').textContent,
                          side: document.querySelector('.rdd-side').textContent, trend: document.querySelectorAll('#rdd-trend path').length }; })()""") or {}
        problems = []
        if not HEAD.match(head): problems.append(f"headline {head!r}")
        if len(r.get("kpis", [])) != 4 or any(BAD.search(k) for k in r.get("kpis", [])): problems.append(f"figures {r.get('kpis')}")
        if BAD.search(r.get("sub", "")) or BAD.search(r.get("side", "")): problems.append("NaN, undefined or null in the text")
        if c["map"] and (not r.get("paths") or r.get("fills", 0) < 2): problems.append(f"map: {r.get('paths')} areas, {r.get('fills')} colours")
        if r.get("trend", 0) < 2: problems.append("trend not drawn")
        problems += errs[:3]
        fails += bool(problems)
        if secs > 8: slow.append(f"{slug} {secs:.1f}s")
        print(f"{'FAIL' if problems else 'ok  '} {slug}: {secs:4.1f}s, {r.get('paths', 0)} areas | {head}" + (f" | {'; '.join(problems)}" if problems else ""), flush=True)
    print(f"smoke: {len(cities) - fails} of {len(cities)} cities pass" + (f"; slow (over 8 s): {', '.join(slow)}" if slow else ""), flush=True)
finally:
    proc.terminate()
