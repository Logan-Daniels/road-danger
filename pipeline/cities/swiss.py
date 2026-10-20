"""Swiss cities mapped by OpenStreetMap's districts, from the Federal Roads Office's (ASTRA) accident locations, with
residents from the Federal Statistical Office's STATPOP hectare grid and the people killed and injured each year from
the cantonal police's table by Gemeinde (ASTRA's own figures, reprinted in each canton's yearly brochure).

Zurich, which has its own statistical Quartiere and population, is built by `zurich.py` instead.

    .venv/bin/python -m pipeline.cities.swiss [slug ...]
"""
from __future__ import annotations

import sys

import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from ..common.switzerland import ASTRA_PAGE, STATPOP_PAGE, accidents, grid_population, municipal_population
from .cologne import totals
from .nrw import levels_for
from .zurich import VUSTA_PAGE

CITIES = {
    "winterthur": {
        "name": "Winterthur", "ags": "230", "osm_key": "swisstopo:BFS_NUMMER", "centre": [47.4988, 8.7237], "big": "Stadtkreise",
        # the row "Winterthur" in the Kantonspolizei Zürich's VUSTA table by Gemeinde: killed, seriously and slightly injured
        "official": {2021: (3, 28, 319), 2022: (0, 27, 345), 2023: (1, 32, 343), 2024: (2, 24, 271), 2025: (2, 16, 303)},
        "official_source": {"name": "Kantonspolizei Zürich, Verkehrsunfallstatistik (VUSTA) 2021 to 2025: accidents and casualties by Gemeinde",
                            "url": VUSTA_PAGE, "licence": "Free use with attribution (Kanton Zürich)"},
        "canton": "Zurich",
    },
    "basel": {
        "name": "Basel", "ags": "2701", "osm_key": "swisstopo:BFS_NUMMER", "centre": [47.5596, 7.5886], "big": "Wohnviertel",
        # the row "Basel" in the Kantonspolizei Basel-Stadt's yearly report, ASTRA's report 110 (accidents and casualties by Gemeinde)
        "official": {2021: (4, 90, 248), 2022: (2, 87, 233), 2023: (3, 95, 279), 2024: (5, 105, 235), 2025: (4, 92, 213)},
        "official_source": {"name": "Kantonspolizei Basel-Stadt, Jahresstatistik Strassenverkehrsunfälle 2021 to 2025: accidents and casualties by Gemeinde",
                            "url": "https://media.bs.ch/original_file/0a2f9968f7253cd8c47b07967f16572660edc2b5/jahresunfallstatistik-2025-kanton-basel-stadt.pdf",
                            "licence": "Free use with attribution (Kanton Basel-Stadt)"},
        "canton": "Basel-Stadt",
    },
    "bern": {
        "name": "Bern", "ags": "351", "osm_key": "swisstopo:BFS_NUMMER", "centre": [46.9480, 7.4474], "big": "Stadtteile",
        "small": "Statistische Bezirke",
        # the City of Bern's yearly figures from ASTRA's accident register, all roads including the motorways
        "official": {2021: (1, 63, 315), 2022: (0, 72, 355), 2023: (1, 44, 375), 2024: (1, 35, 280), 2025: (1, 34, 298)},
        "official_source": {"name": "City of Bern, Direktion für Tiefbau, Verkehr und Stadtgrün: casualties in the city from ASTRA's register (media releases for 2024 and 2025)",
                            "url": "https://www.bern.ch/mediencenter/medienmitteilungen/aktuell_ptk/veloverkehr-in-der-stadt-bern-nimmt-weiter-zu/dokumente/grafiken-verkehrszahlen-2025.pdf",
                            "licence": "Free use with attribution (Stadt Bern)"},
        "canton": "Bern",
    },
    "geneva": {
        "name": "Geneva", "ags": "6621", "osm_key": "swisstopo:BFS_NUMMER", "centre": [46.2044, 6.1432], "big": "Sections",
        "small": "Quartiers",
        # people killed, seriously and slightly injured in the City of Geneva's four sections (Cité, Eaux-Vives, Plainpalais,
        # Petit-Saconnex), summed from the canton's export of ASTRA's register (SITG OTC_ACCIDENTS, NB_TUES and so on)
        "official": {2021: (3, 181, 414), 2022: (3, 158, 430), 2023: (4, 170, 443), 2024: (5, 167, 407), 2025: (1, 164, 408)},
        "official_source": {"name": "Canton of Geneva (Office cantonal du génie civil), Accidents de la circulation depuis 2010 (SITG OTC_ACCIDENTS, from ASTRA's register)",
                            "url": "https://ckan.opendata.swiss/perma/OTC_ACCIDENTS@canton-geneve", "licence": "Open use with attribution (SITG)"},
        "canton": "Geneva",
    },
}
FILES = ["areas.geojson", "districts.geojson"]


def build(slug: str) -> None:
    c = CITIES[slug]
    raw, _, web = dirs(slug)
    lv = levels_for(c, raw)
    if not lv:
        raise SystemExit(f"{c['name']}: no usable OpenStreetMap district level")
    a = accidents(int(c["ags"]))
    years = [y for y in sorted(c["official"]) if (a.year == y).any()]
    a = a[a.year.isin(years)]
    first = lv[0][2]
    p, outside = points_in_areas(a, "E", "N", 2056, first, ["id"], 100)
    if outside > 0.03 * max(len(a), 1):
        raise SystemExit(f"{c['name']}: OSM districts miss {outside:,} of {len(a):,} accidents")
    two = len(lv) == 2
    if two:
        p["pid"] = p["id"].map(first.set_index("id")["parent"])
    levels, shapes = [], []
    for i, (kind, label, g) in enumerate(lv):
        g = g.copy()
        g["resident"] = grid_population(g).values
        ids = sorted(g["id"], key=int)
        counts = flat_counts(p, "id" if i == 0 else "pid", ids, years, USERS, SEVERITIES)
        res = g.set_index("id")["resident"]
        levels.append({"key": kind, "label": label, "file": FILES[i], "roads": {},
                       "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}})
        shapes.append((g, FILES[i], "parent" if (i == 0 and two) else None, 10 if i == 0 else 15))
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "end of 2022 (STATPOP hectare grid)"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    for g, file, parent, tol in shapes:
        write_areas(g, web / file, "id", "name", parent_col=parent, tolerance=tol)
    off = {y: dict(zip(SEVERITIES, c["official"][y])) for y in years}
    tot = totals(off, a, years)
    pop = municipal_population(int(c["ags"]))
    grid = int(shapes[0][0]["resident"].sum())
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, pop, 2022, ksi=True), pretty=True)
    lvs = [(l["key"], l["label"], len(l["areas"])) for l in levels]
    write_json(web / "meta.json", meta(slug, c, years, lvs, pop, grid), pretty=True)
    print(f"{c['name']}: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed ({outside:,} outside); "
          f"levels {[(l['label'], len(l['areas'])) for l in levels]}; official killed { {y: c['official'][y][0] for y in years} }; "
          f"population {pop:,} (end of 2022); grid {grid:,}")
    report(web)


def meta(slug, c, years, lv, pop, grid) -> dict:
    mapped = " and ".join(f"{n} {label}" for _, label, n in lv)
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": c["name"], "country": "Switzerland", "country_code": "CH",
        "centre": c["centre"], "counts": "collisions",
        "boundary": {"description": f"The City of {c['name']}, mapped by its {mapped}",
                     "source": "OpenStreetMap's administrative boundaries (admin levels 10 and 9)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": 2022, "source": "Federal Statistical Office (BFS), STATPOP 2022: permanent residents at the end of 2022",
                       "url": STATPOP_PAGE, "when": "31 December 2022"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured, as the police recorded it (life-threatening and other serious injuries)",
            "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury registered by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "AccidentSeverityCategory as1 (map); Getötete (totals)", "serious": "as2 (map); Schwerverletzte (totals)",
                         "slight": "as3 (map); Leichtverletzte (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a bicycle or e-bike (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle (and no pedestrian or bicycle)",
                     "Car occupant": "every other accident: cars, goods vehicles, buses and the rest",
                     "Bus passenger": "not separated", "Other": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": k, "label": label, "count": n, "boundary": f"{c['name']}'s {n} {label} (OpenStreetMap)"} for k, label, n in lv],
        "match": f"Accidents placed in the area their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Federal Roads Office (ASTRA), road traffic accident locations with personal injury since 2011", "url": ASTRA_PAGE,
             "licence": "Open use with attribution (opendata.swiss)"},
            c["official_source"],
            {"name": "Federal Statistical Office (BFS), STATPOP 2022 geodata (residents by hectare and by municipality)", "url": STATPOP_PAGE,
             "licence": "Open use with attribution"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright",
             "licence": "Open Database License 1.0"},
        ],
        "attribution": f"Federal Roads Office (ASTRA), Federal Statistical Office (BFS), the cantonal police of {c['canton']} and © OpenStreetMap contributors.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The accident records say whether a pedestrian, bicycle or motorcycle was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, then motorcyclist; all others count as car occupants.",
            "The city's yearly totals are the cantonal police's figures for the municipality, shared out by road user in the proportions of the mapped accidents.",
            f"The areas' residents come from STATPOP's 2022 hectare grid (each hectare placed by its centre; hectares of 1 to 3 people are published as 3): {grid:,} in all, against {pop:,} for the municipality.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
