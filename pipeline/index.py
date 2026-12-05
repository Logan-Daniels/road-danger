"""Write data/web/cities.json, the list of cities the site offers, from each city's meta.json and summary.json.

    .venv/bin/python -m pipeline.index
"""
from __future__ import annotations

import json
from pathlib import Path

from .common.export import write_json
from .common.schema import SCHEMA_VERSION, WEB
from .common import workday_city
from .tidy import tidy


# Cities built but not yet published; listed here so they stay off the site. (Taipei was held here from run 48 until
# Logan approved publishing it on 5 December 2026.)
HOLD: set[str] = set()


MISSING = json.loads((Path(__file__).resolve().parents[1] / "data" / "workday_missing.json").read_text(encoding="utf-8"))


def workday(d, population: int) -> dict | None:
    """The city's workday population (population key "w": residents, minus employed residents, plus the people who
    work in the area; see SCHEMA.md). The census or survey gives the ratio of workday population to residents over the
    map's areas; applied to the city's headline residents, it gives a workday population on the same footing as the
    per-resident rates (DECISIONS.md, 2026-12-05). Where the map's areas have only a census taken during lockdowns, the
    whole city's ratio from the census before the pandemic replaces it (common/workday_city.py), and `areas` keeps the
    map's own."""
    areas = None
    if (d / "map.json").exists():
        m = json.loads((d / "map.json").read_text(encoding="utf-8"))
        keys = [p["key"] for p in m["population"]]
        if "w" in keys and "r" in keys:
            iw, ir = keys.index("w"), keys.index("r")
            lv = m["levels"][0]["areas"].values()
            w, r = sum(a["pop"][iw] for a in lv), sum(a["pop"][ir] for a in lv)
            if r > 0 and w > 0:
                entry = m["population"][iw]
                areas = {"ratio": round(w / r, 3), "year": entry.get("year"), "when": entry.get("when") or f"{entry.get('year')} Census"}
    ov = workday_city.override(d.name, population)
    if ov:
        out = {"ratio": ov["ratio"], "value": int(round(population * ov["ratio"])), "year": ov["year"], "when": ov["when"],
               **({"source": ov["source"]} if ov.get("source") else {})}  # listed with the city's sources on the page
        return {**out, "areas": areas} if areas else out
    return {"ratio": areas["ratio"], "value": int(round(population * areas["ratio"])), "year": areas["year"], "when": areas["when"]} if areas else None


def per_workday(s: dict, wd: dict) -> dict:
    """The latest five years' deaths (and KSI) per 100,000 workday population, from the yearly totals."""
    years = s["years"]
    window = [i for i, y in enumerate(years) if s["recent"]["years"][0] <= y <= s["recent"]["years"][1]]
    out = {"deaths_per_100k_w": round(sum(s["deaths"][i] for i in window) / len(window) / wd["value"] * 1e5, 2)}
    if "ksi" in s and "ksi" in s["recent"]:
        out["ksi_per_100k_w"] = round(sum(s["ksi"][i] for i in window) / len(window) / wd["value"] * 1e5, 1)
    return out


def trend(s: dict) -> dict | None:
    """Deaths a year in the latest five years against the five before (three and three where a city has six to nine
    years), from the yearly totals; None with fewer than six years."""
    years, deaths = s["years"], s["deaths"]
    k = 5 if len(years) >= 10 else 3 if len(years) >= 6 else 0
    if not k:
        return None
    before, after = sum(deaths[-2 * k:-k]) / k, sum(deaths[-k:]) / k
    return {"before": [years[-2 * k], years[-k - 1]], "after": [years[-k], years[-1]], "deaths_before": round(before, 1),
            "deaths_after": round(after, 1), "change_pct": round((after / before - 1) * 100, 1) if before > 0 else None}


def shares(s: dict) -> dict | None:
    """Each road user's share of deaths in the latest five years, where the source separates road users at all."""
    sh = {k: v for k, v in s.get("death_shares", {}).items() if k != "years"}
    return {"years": s["death_shares"]["years"], **sh} if len(sh) > 1 else None


def main() -> None:
    for d in sorted(p for p in WEB.iterdir() if p.is_dir() and p.name not in HOLD):
        dropped = tidy(d.name)  # road-user groups the source doesn't separate (pipeline/tidy.py)
        if dropped:
            print(f"tidy {d.name}: dropped {', '.join(dropped)}")
    cities = []
    for d in sorted(p for p in WEB.iterdir() if (p / "meta.json").exists() and (p / "summary.json").exists() and p.name not in HOLD):
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        wd = workday(d, meta["population"]["value"])
        if wd:
            s["recent"] = {**s["recent"], **per_workday(s, wd)}
        cities.append({
            "slug": meta["slug"], "name": meta["name"], "country": meta["country"], "country_code": meta["country_code"],
            "centre": meta["centre"], "population": meta["population"]["value"], "years": meta["years"],
            "map": (d / "map.json").exists(), "links": (d / "links.geojson").exists(),
            "ksi_group": meta.get("comparable", {}).get("ksi"), "recent": s["recent"],
            # for the page's notes on definitions: days within which a death counts (null where it varies), whether the
            # source separates serious injuries, and whether the map counts collisions rather than people
            "fatal_days": meta["definitions"].get("fatal_days"),
            "serious": (lambda v: v not in ("", "none") and not v.startswith("not "))(str(meta.get("severity_map", {}).get("serious", "")).strip().lower()),  # "none" or "not separated": no serious injuries
            "unit": json.loads((d / "map.json").read_text(encoding="utf-8")).get("unit", "people") if (d / "map.json").exists() else "people",
            # whether the totals and headline count fatal collisions rather than people killed (no count of people is
            # published), and deaths counted only at the scene rather than within a period
            "totals_unit": meta.get("totals", "people"), "fatal_rule": meta["definitions"].get("fatal_rule"),
            # the denominator the page uses by default: workday population where the city has one ("w"), else residents
            # ("r"); `workday` holds its ratio to residents, its value and its source year (null where there is none)
            "denom": "w" if wd else "r", "workday": wd,
            # where there's none, why (data/workday_missing.json; the audit flags a city with neither)
            **({"workday_note": MISSING[d.name]} if not wd and d.name in MISSING else {}),
            # for the dashboard's comparisons: the change in deaths a year, and who was killed
            "trend": trend(s), "shares": shares(s),
        })
    write_json(WEB / "cities.json", {"schema": SCHEMA_VERSION, "cities": cities}, pretty=True)
    print(f"cities.json: {len(cities)} cities: {', '.join(c['name'] for c in cities)}")


if __name__ == "__main__":
    main()
