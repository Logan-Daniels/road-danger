"""Facts about the project for the page's "How I built it" section and its downloads, counted from the code and the
outputs so the page never carries a hand-typed figure. Writes data/web/build.json (the counts) and data/web/cities.csv
(every city's figures, both ways); pipeline.sync_site runs it and copies both to the site.

    .venv/bin/python -m pipeline.site_facts
"""
from __future__ import annotations

import csv
import json

from .common.export import write_json
from .common.schema import ROOT, WEB

PIPELINE = ROOT / "pipeline"


def facts(cities: list[dict]) -> dict:
    files = sorted(PIPELINE.rglob("*.py"))
    lines = sum(sum(1 for line in f.read_text(encoding="utf-8").splitlines() if line.strip()) for f in files)
    # a builder is a module that writes a city's files (shared builders such as gb.py write many cities)
    builders = [f for f in sorted((PIPELINE / "cities").rglob("*.py")) if '"meta.json"' in f.read_text(encoding="utf-8")]
    people = collisions = areas = 0
    first, last, sources, stretches = 9999, 0, set(), 0
    for c in cities:
        meta = json.loads((WEB / c["slug"] / "meta.json").read_text(encoding="utf-8"))
        sources.update(s["name"] for s in meta.get("sources", []))
        first, last = min(first, c["years"][0]), max(last, c["years"][1])
        if (WEB / c["slug"] / "links_summary.json").exists():
            stretches += json.loads((WEB / c["slug"] / "links_summary.json").read_text(encoding="utf-8"))["pooled"]["stretches"]
        mp = WEB / c["slug"] / "map.json"
        if not mp.exists():
            continue
        m = json.loads(mp.read_text(encoding="utf-8"))
        level = m["levels"][0]["areas"]
        areas += len(level)
        n = sum(sum(a["c"]) for a in level.values())
        if m.get("unit") == "collisions":
            collisions += n
        else:
            people += n
    audit = json.loads((WEB / "audit.json").read_text(encoding="utf-8")) if (WEB / "audit.json").exists() else {}
    return {
        "cities": len(cities), "countries": len({c["country"] for c in cities}), "mapped": sum(1 for c in cities if c["map"]),
        "workday": sum(1 for c in cities if c.get("denom") == "w"), "road_by_road": sum(1 for c in cities if c["links"]),
        "people_mapped": round(people), "collisions_mapped": round(collisions), "areas": areas, "years": [first, last],
        "stretches": stretches, "sources": len(sources), "python_lines": lines, "modules": len(files), "builders": len(builders),
        # unit tests of the method, run by GitHub Actions on every push
        "tests": sum(f.read_text(encoding="utf-8").count("\ndef test_") for f in sorted((WEB.parents[1] / "tests").glob("test_*.py"))),
        "audit": {k: audit.get(k) for k in ("cities_checked", "cities_flagged", "explained")},
    }


def within(c: dict) -> str:
    return ("at the scene" if c.get("fatal_rule") == "scene" else "24 hours" if c.get("fatal_days") == 1
            else f"{c['fatal_days']} days" if c.get("fatal_days") else "not stated")


def table(cities: list[dict]) -> None:
    """Every city's headline figures, per resident and (where it has one) per workday population, with what they count."""
    head = ["city", "country", "years", "deaths_a_year", "deaths_counted_within", "deaths_are", "residents", "deaths_per_100k_residents",
            "workday_population", "workday_ratio", "workday_source", "deaths_per_100k_workday", "default_denominator",
            "ksi_per_100k_residents", "ksi_per_100k_workday", "pedestrians_share_of_deaths_pct", "change_in_deaths_pct", "change_compares"]
    with open(WEB / "cities.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(head)
        for c in sorted(cities, key=lambda c: (c["country"], c["name"])):
            r, wd, t = c["recent"], c.get("workday") or {}, c.get("trend") or {}
            w.writerow([c["name"], c["country"], f"{r['years'][0]}-{r['years'][1]}", r["deaths"], within(c),
                        "fatal collisions" if c.get("totals_unit") == "collisions" else "people killed", c["population"],
                        r["deaths_per_100k"], wd.get("value", ""), wd.get("ratio", ""), wd.get("when", ""), r.get("deaths_per_100k_w", ""),
                        "workday population" if c.get("denom") == "w" else "residents", r.get("ksi_per_100k", ""), r.get("ksi_per_100k_w", ""),
                        (c.get("shares") or {}).get("Pedestrian", ""), t.get("change_pct", ""),
                        f"{t['after'][0]}-{t['after'][1]} against {t['before'][0]}-{t['before'][1]}" if t else ""])


def notes(cities: list[dict]) -> None:
    """Every city's notes for the page's "Notes by city" (loaded only when a reader opens it): its boundary, how deaths
    are defined, its denominator and its caveats, grouped by country."""
    out = {}
    for c in sorted(cities, key=lambda c: (c["country"], c["name"])):
        meta = json.loads((WEB / c["slug"] / "meta.json").read_text(encoding="utf-8"))
        wd = c.get("workday")
        out.setdefault(c["country"], []).append({
            "slug": c["slug"], "name": c["name"], "boundary": meta["boundary"]["description"],
            "deaths": meta["definitions"].get("fatal"), "per": f"workday population ({wd['when']})" if wd else "residents",
            "notes": meta.get("caveats", [])})
    write_json(WEB / "notes.json", out)


def main() -> None:
    cities = json.loads((WEB / "cities.json").read_text(encoding="utf-8"))["cities"]
    f = facts(cities)
    write_json(WEB / "build.json", f, pretty=True)
    table(cities)
    notes(cities)
    print(f"site facts: {f}")


if __name__ == "__main__":
    main()
