"""Check the ported London numbers against London v1 (tag london-v1).

    .venv/bin/python -m pipeline.cities.london.check_v1
"""
from __future__ import annotations

import json
import sys

import numpy as np

from ...common.schema import ROOT, WEB

V1 = ROOT.parent / "london-road-safety" / "data" / "web" / "map.json"


def main() -> int:
    old = json.loads(V1.read_text())
    new = json.loads((WEB / "london" / "map.json").read_text())
    problems = 0
    if old["years"] != new["years"] or old["users"] != new["users"]:
        print("years or users differ:", old["years"], new["years"], old["users"], new["users"])
        problems += 1
    for v1_key, level in (("wards", new["levels"][0]), ("boroughs", new["levels"][1])):
        a, b = old[v1_key], level["areas"]
        if set(a) != set(b):
            print(f"{v1_key}: area ids differ ({len(a)} in v1, {len(b)} now)")
            problems += 1
        worst = {}
        for code in set(a) & set(b):
            for k in ("pop", "c", "m", "t", "cy", "bu"):
                d = float(np.max(np.abs(np.asarray(a[code][k], float) - np.asarray(b[code][k], float))))
                worst[k] = max(worst.get(k, 0.0), d)
        totals = {k: (round(sum(sum(x[k]) for x in a.values()), 1), round(sum(sum(x[k]) for x in b.values()), 1))
                  for k in ("c", "m", "t")}
        print(f"{v1_key}: largest difference from v1 by field {worst}; totals (v1, now) {totals}")
        problems += sum(v > 0.011 for v in worst.values())
    print("matches v1" if not problems else f"{problems} differences from v1")
    return problems


if __name__ == "__main__":
    sys.exit(main())
