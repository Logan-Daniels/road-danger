"""Stuttgart from the statistical offices' accident atlas (Unfallatlas), by OpenStreetMap's Stadtbezirke and Stadtteile
with residents from the 2022 Census's 100 m grid, and yearly totals from the Stuttgart police (as frankfurt.py).

As for the other German cities, the map counts accidents, each by its worst injury and given to its most vulnerable
party. The totals count people: the Polizeipräsidium Stuttgart's yearly figures for the city area (Gemarkung Stuttgart),
transcribed from its Verkehrsunfallstatistik 2024 (the five-year chart of people hurt, 2020 to 2024, whose three
figures sum to each year's total) and its Verkehrsunfallbilanz 2025, and shared out by road user in the atlas's
proportions. The headline population is Destatis's official figure for the municipality (Gemeindeverzeichnis, Census
2022 basis). Stuttgart was first built from the atlas alone (germany_atlas.py).

    .venv/bin/python -m pipeline.cities.stuttgart
"""
from __future__ import annotations

import re

import openpyxl
import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.geo import points_in_areas
from ..common.germany import ZENSUS_PAGE, census_population
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .cologne import totals
from .leipzig import atlas
from .munich import fetch
from .nrw import levels_for

SLUG, CRS, START, LAST = "stuttgart", 25832, 2021, 2025
CITY = {"name": "Stuttgart", "ags": "08111000", "small": "Stadtteile", "big": "Stadtbezirke"}
# Polizeipräsidium Stuttgart: Verkehrsunfallstatistik 2024, "Unfallentwicklung: verunglückte Personen" (p. 8, 2020 to 2024),
# and Verkehrsunfallbilanz 2025: people killed, seriously injured and slightly injured in the city area
POLICE = {2021: (5, 173, 1701), 2022: (2, 171, 1850), 2023: (7, 202, 1948), 2024: (7, 193, 1953), 2025: (9, 205, 1818)}
POLICE_URL = "https://ppstuttgart.polizei-bw.de/wp-content/uploads/sites/3/2025/09/PP-Stuttgart-Broschuere-VU-Statistik-2024-6MB.pdf"
POLICE_2025 = "https://ppstuttgart.polizei-bw.de/wp-content/uploads/sites/3/2026/04/Verkehrsunfallstatistik-2025-barrierefrei-1.pdf"
GV = ("https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/Administrativ/Archiv/GVAuszugQ/"
      "AuszugGV4QAktuell.xlsx?__blob=publicationFile")
GV_PAGE = "https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/_inhalt.html"
FILES = ["areas.geojson", "districts.geojson"]


def official_population(raw, ags: str) -> tuple[int, str]:
    """A municipality's official population on the Gemeindeverzeichnis's date (Census 2022 basis), from Destatis."""
    wb = openpyxl.load_workbook(fetch(GV, raw / "gv_aktuell.xlsx", {"User-Agent": "Mozilla/5.0"}), read_only=True, data_only=True)
    ws = wb[next(n for n in wb.sheetnames if n.startswith("Onlineprodukt"))]
    key, when = (ags[:2], ags[2], ags[3:5], "0000", ags[5:]), None
    loose = None  # a municipality inside a Gemeindeverband (such as the Region Hannover's) has a VB code other than 0000
    for row in ws.iter_rows(values_only=True):
        first = next((c for c in row if c is not None), None)
        if when is None and isinstance(first, str) and (m := re.search(r"am (\d{2})\.(\d{2})\.(\d{4})", first)):
            when = f"{int(m.group(1))} {pd.Timestamp(int(m.group(3)), int(m.group(2)), 1).strftime('%B')} {m.group(3)}"
        if row[0] == "60" and tuple(row[2:7]) == key:
            return int(row[9]), when
        if row[0] == "60" and tuple(row[2:5]) == key[:3] and row[6] == key[4] and loose is None:
            loose = int(row[9])
    if loose is not None:
        return loose, when
    raise RuntimeError(f"{ags} not found in the Gemeindeverzeichnis")


def build() -> None:
    raw, _, web = dirs(SLUG)
    lv = levels_for(CITY, raw)
    if not lv:
        raise SystemExit("Stuttgart: no usable OpenStreetMap district level")
    a = atlas(raw, "unfallorte_stuttgart.csv", "8", "1", "11", START, LAST)
    off = {y: dict(zip(SEVERITIES, POLICE[y])) for y in POLICE}
    years = [y for y in range(START, LAST + 1) if y in off and (a.year == y).any()]
    a = a[a.year.isin(years)]
    first = lv[0][2]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, first, ["id"], 100)
    if outside > 0.03 * max(len(a), 1):
        raise SystemExit(f"Stuttgart: OSM districts miss {outside:,} of {len(a):,} accidents")
    two = len(lv) == 2
    if two:
        p["pid"] = p["id"].map(first.set_index("id")["parent"])
    levels, shapes = [], []
    for i, (kind, label, g) in enumerate(lv):
        g = g.copy()
        g["resident"] = census_population(g).values
        ids = sorted(g["id"], key=int)
        counts = flat_counts(p, "id" if i == 0 else "pid", ids, years, USERS, SEVERITIES)
        res = g.set_index("id")["resident"]
        levels.append({"key": kind, "label": label, "file": FILES[i], "roads": {},
                       "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}})
        shapes.append((g, FILES[i], "parent" if (i == 0 and two) else None, 10 if i == 0 else 15))
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "2022 Census (15 May 2022), 100 m grid"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    for g, file, parent, tol in shapes:
        write_areas(g, web / file, "id", "name", parent_col=parent, tolerance=tol)
    pop, when = official_population(raw, CITY["ags"])
    grid = int(shapes[0][0]["resident"].sum())
    tot = totals(off, a, years)
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, pop, int(when[-4:]), ksi=True), pretty=True)
    lvs = [(l["key"], l["label"], len(l["areas"])) for l in levels]
    write_json(web / "meta.json", meta(years, lvs, pop, when, grid), pretty=True)
    print(f"Stuttgart: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(first)} {lv[0][1]} ({outside:,} outside); "
          f"levels {[(l['label'], len(l['areas'])) for l in levels]}; police killed { {y: off[y]['fatal'] for y in years} }; "
          f"population {pop:,} ({when}); grid {grid:,}")
    report(web)


def meta(years, lv, pop, when, grid) -> dict:
    mapped = " and ".join(f"{n} {label}" for _, label, n in lv)
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Stuttgart", "country": "Germany", "country_code": "DE", "nation": "Baden-Württemberg",
        "centre": [48.7758, 9.1829], "counts": "collisions",
        "boundary": {"description": f"The City of Stuttgart, mapped by its {mapped}",
                     "source": "OpenStreetMap's administrative boundaries (admin levels 10 and 9)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": int(when[-4:]),
                       "source": f"Destatis, Gemeindeverzeichnis: official population at {when} (Census 2022 basis); the map's areas use the "
                                 f"2022 Census's 100 m grid ({grid:,} residents in all)",
                       "url": GV_PAGE, "when": when},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police; the city's totals are the police's figures for the city area",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete (police totals)", "serious": "UKATEGORIE 2 (map); Schwerverletzte (police totals)",
                         "slight": "UKATEGORIE 3 (map); Leichtverletzte (police totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a cyclist (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped", "Other": "other road users, such as e-scooters, buses and trams",
                     "Car occupant": "involving cars and goods vehicles only"},
        "comparable": {"ksi": None},
        "levels": [{"key": k, "label": label, "count": n, "boundary": f"Stuttgart's {n} {label} (OpenStreetMap)"} for k, label, n in lv],
        "match": f"Accidents placed in the {lv[0][1][:-1]} their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Polizeipräsidium Stuttgart, Verkehrsunfallstatistik 2024 (people hurt in the city area, 2020 to 2024)", "url": POLICE_URL,
             "licence": "Published statistics (police annual report)"},
            {"name": "Polizeipräsidium Stuttgart, Verkehrsunfallbilanz 2025", "url": POLICE_2025, "licence": "Published statistics (police annual report)"},
            {"name": "Destatis, Gemeindeverzeichnis (GV-ISys), municipalities by area and population", "url": GV_PAGE,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright",
             "licence": "Open Database License 1.0"},
            {"name": "Statistische Ämter des Bundes und der Länder, Zensus 2022: population in 100 m grid cells", "url": ZENSUS_PAGE,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas, Zensus 2022), Polizeipräsidium Stuttgart, Destatis and © OpenStreetMap contributors.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's totals by road user share the police's yearly counts of people out in the atlas's proportions.",
            "The totals are the Stuttgart police's yearly figures for the city area (Gemarkung Stuttgart), from its 2024 statistics (2020 to 2024) and its 2025 review; 2021 to 2025 are used, as for the other cities.",
            f"The map's areas are OpenStreetMap's administrative boundaries, and their residents come from the 2022 Census's 100 m grid (each cell placed by its centre): {grid:,} in all, against the official {pop:,} at {when}.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
