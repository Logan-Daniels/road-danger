"""External link check for the road danger page: every link in the built page and every city's sources (which the
dashboard shows), checked with HEAD and, if refused, a streamed GET (no bodies downloaded). Prints the links that don't
answer 2xx or 3xx with the cities that cite them. Many government sites refuse scripts (403) but work in a browser, and
the page's preconnect hints (fonts.googleapis.com, fonts.gstatic.com) aren't links, so read the list rather than
counting it. Build the site first.

    .venv/bin/python tools/link_check.py
"""
import concurrent.futures as cf
import glob
import json
import re
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT.parent / "logan-daniels.com" / "dist" / "projects" / "road-danger" / "index.html"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
      "Accept": "text/html,application/xhtml+xml,*/*"}


def check(u: str):
    try:
        r = requests.head(u, headers=UA, allow_redirects=True, timeout=25)
        if r.status_code >= 400:
            r = requests.get(u, headers=UA, allow_redirects=True, timeout=25, stream=True)
            r.close()
        return u, r.status_code
    except Exception as e:  # certificate and connection errors
        return u, type(e).__name__


def main() -> None:
    links: dict[str, set] = {}
    for u in re.findall(r'href="(https?://[^"]+)"', PAGE.read_text(encoding="utf-8")):
        links.setdefault(u.replace("&amp;", "&"), set()).add("page")
    for p in sorted(glob.glob(str(ROOT / "data" / "web" / "*" / "meta.json"))):
        m = json.loads(Path(p).read_text(encoding="utf-8"))
        for s in m.get("sources", []):
            if str(s.get("url", "")).startswith("http"):
                links.setdefault(s["url"], set()).add(m["slug"])
    # city-wide workday sources live in cities.json (common/workday_city.py), not in each city's meta.json
    for c in json.loads((ROOT / "data" / "web" / "cities.json").read_text(encoding="utf-8"))["cities"]:
        u = str(((c.get("workday") or {}).get("source") or {}).get("url", ""))
        if u.startswith("http"):
            links.setdefault(u, set()).add(c["slug"])
    res = list(cf.ThreadPoolExecutor(10).map(check, links))
    bad = [(u, c) for u, c in res if not (isinstance(c, int) and c < 400)]
    print(f"links: {len(res)} checked, {len(res) - len(bad)} answer, {len(bad)} don't")
    for u, c in sorted(bad, key=lambda x: str(x[1])):
        print(f"  {c} {u} ({', '.join(sorted(links[u]))[:80]})")


if __name__ == "__main__":
    main()
