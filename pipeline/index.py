"""Write data/web/cities.json, the list of cities the site offers, from each city's meta.json and summary.json.

    .venv/bin/python -m pipeline.index
"""
from __future__ import annotations

import json

from .common.export import write_json
from .common.schema import SCHEMA_VERSION, WEB


# Cities built by another session and not yet committed (see PROGRESS.md); listed here so they stay off the site until
# their owner commits them. Remove a slug once its builder and data are committed.
HOLD = {"taipei"}

def main() -> None:
    cities = []
    for d in sorted(p for p in WEB.iterdir() if (p / "meta.json").exists() and (p / "summary.json").exists() and p.name not in HOLD):
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
        cities.append({
            "slug": meta["slug"], "name": meta["name"], "country": meta["country"], "country_code": meta["country_code"],
            "centre": meta["centre"], "population": meta["population"]["value"], "years": meta["years"],
            "map": (d / "map.json").exists(), "links": (d / "links.geojson").exists(),
            "ksi_group": meta.get("comparable", {}).get("ksi"), "recent": s["recent"],
        })
    write_json(WEB / "cities.json", {"schema": SCHEMA_VERSION, "cities": cities}, pretty=True)
    print(f"cities.json: {len(cities)} cities: {', '.join(c['name'] for c in cities)}")


if __name__ == "__main__":
    main()
