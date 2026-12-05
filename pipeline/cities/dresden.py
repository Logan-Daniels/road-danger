"""Dresden from the statistical offices' accident atlas (Unfallatlas), by its 10 Stadtbezirke and 9 Ortschaften
(OpenStreetMap's boundaries), with residents from the city's register and yearly totals from the Dresden police.

As for the other German cities, the map counts accidents, each by its worst injury and given to its most vulnerable
party. The totals count people: the Polizeidirektion Dresden's yearly figures for the city (motorways excluded),
transcribed from its annual press releases and shared out by road user in the atlas's proportions. Saxony's
statistics office's figures for the latest year (its guest download gives no other) are a cross-check.

The city's open data portal (opendata.dresden.de, a DCAT catalogue with no CKAN API) serves each table at
/dcat-ap/dataset/<id>/content.csv; it has no district boundaries, so they come from OpenStreetMap.

    .venv/bin/python -m pipeline.cities.dresden
"""
from __future__ import annotations

import collections
import csv
import json
import re

import geopandas as gpd
import osm2geojson
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .cologne import totals
from .leipzig import atlas
from .munich import fetch

SLUG, CRS, START, LAST = "dresden", 25833, 2016, 2025
AGS = "14612000"  # ULAND 14, statistical region 6 (Dresden), Kreis 12
# Polizeidirektion Dresden, Polizeiliche Verkehrsunfallstatistik, Landeshauptstadt Dresden (without motorways): people
# killed, seriously injured and slightly injured. 2016 to 2020 from press release 270/21, 2021 from 244/22, 2022 to 2024
# from 243/25 and 2025 from 247/26 (2,543 casualties, 7 killed and 338 seriously injured, so 2,198 slightly injured).
POLICE = {2016: (9, 390, 2182), 2017: (4, 408, 2097), 2018: (8, 405, 2266), 2019: (7, 407, 2210), 2020: (10, 404, 2023),
          2021: (3, 341, 1800), 2022: (6, 358, 2262), 2023: (6, 377, 2190), 2024: (7, 368, 2271), 2025: (7, 338, 2198)}
POLICE_URL = "https://web.archive.org/web/20240629161746/https://polizei.sachsen.de/de/dokumente/PDD/20220503X244XAnlageXDD.pdf"
OVERPASS = "https://overpass.kumi.systems/api/interpreter"
QUERY = ('[out:json][timeout:120];area["de:amtlicher_gemeindeschluessel"="14612000"]->.dd;'
         '(relation(area.dd)["boundary"="administrative"]["admin_level"~"^(9|10)$"];);out geom;')
DCAT = "https://opendata.dresden.de/dcat-ap/dataset/{}/content.csv"
EWR_ID = "de-sn-dresden-einwohner___md_21e_2025_-_3112_od_bevoelkerung__ab_stadtteil_hauptwohner_13_altersklassen"
OFF_ID = "de-sn-dresden-amtliche_einwohnerzahl_des_statistischen_landesamtes_sachsen"
SAXONY = ("https://www.statistik.sachsen.de/genonline/online?sequenz=tabelleDownload&selectionname=46241-003Z"
          "&regionalschluessel={}&format=csv")
PLAIN = {"User-Agent": "Mozilla/5.0"}


def residents(raw) -> tuple[dict[str, int], dict[str, str], dict[str, str], str]:
    """Residents (main home) by Stadtbezirk or Ortschaft, each one's Stadtbezirk with its assigned Ortschaften, and the date."""
    rows = list(csv.reader(fetch(DCAT.format(EWR_ID), raw / "einwohner_stadtteile_2025.csv", PLAIN).read_text(encoding="utf-8-sig")
                           .splitlines(), delimiter=";"))
    pop, parent, label = collections.Counter(), {}, {}
    for r in rows[1:]:
        if len(r) >= 7 and r[6].strip().isdigit():
            name = re.sub(r"^(StB \d+|OS) ", "", r[3].strip())
            pop[name] += int(r[6])
            n = re.match(r"StB (\d+) (.+)", r[2].strip())
            parent[name], label[n.group(1)] = n.group(1), n.group(2)
    return dict(pop), parent, label, rows[1][0]


def official(raw) -> tuple[int, str]:
    """The state statistics office's official population on its latest date, as the city publishes it."""
    rows = [r for r in csv.reader(fetch(DCAT.format(OFF_ID), raw / "amtliche_einwohnerzahl.csv", PLAIN).read_text(encoding="utf-8-sig")
                                  .splitlines(), delimiter=";") if len(r) >= 3 and r[2].strip().isdigit()]
    day, year, value = rows[-1][0].strip(), rows[-1][1].strip(), int(rows[-1][2])
    return value, f"{int(day.split('.')[0])} {'December' if day.split('.')[1] == '12' else 'March'} {year}"


def saxony(raw) -> tuple[int, int, int, int] | None:
    try:
        for line in fetch(SAXONY.format(AGS), raw / "saxony_46241-003Z.csv", PLAIN).read_text(encoding="latin-1").splitlines():
            p = line.split(";")
            if len(p) >= 10 and p[0].strip() == AGS:
                n = lambda v: int(v) if v.strip().isdigit() else 0
                return int(p[2]), n(p[7]), n(p[8]), n(p[9])
    except Exception as e:
        print("  Saxony cross-check unavailable:", e)
    return None


def areas(raw) -> gpd.GeoDataFrame:
    """OpenStreetMap's admin_level 9 areas in Dresden: the 10 Stadtbezirke and 9 Ortschaften."""
    f = raw / "osm_admin.json"
    if not f.exists():
        r = requests.post(OVERPASS, data={"data": QUERY}, headers=UA, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    g = gpd.GeoDataFrame.from_features(osm2geojson.json2geojson(json.loads(f.read_text()))["features"], crs=4326)
    g["level"] = g["tags"].map(lambda t: t.get("admin_level"))
    g["name"] = g["tags"].map(lambda t: t.get("name"))
    g = g[(g["level"] == "9") & g.geometry.geom_type.isin(["Polygon", "MultiPolygon"])][["name", "geometry"]]
    g = g.dissolve(by="name").reset_index().to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    return g


def build() -> None:
    raw, _, web = dirs(SLUG)
    g = areas(raw)
    pop, parent, label, pop_year = residents(raw)
    missing = sorted(set(g["name"]) ^ set(pop))
    if missing:
        raise SystemExit(f"Dresden: names that don't match between OSM and the register: {missing}")
    stb = sorted(n for n in g["name"] if any(parent[n] == k and label[k].split("/")[0] == n for k in label))
    ids = {n: parent[n] for n in stb} | {n: str(10 + i) for i, n in enumerate(sorted(set(g["name"]) - set(stb)))}
    g["id"], g["parent"], g["resident"] = g["name"].map(ids), g["name"].map(parent), g["name"].map(pop)
    b = g.dissolve(by="parent", aggfunc={"resident": "sum"}).reset_index().rename(columns={"parent": "id"})
    b["name"] = b["id"].map(label)
    a = atlas(raw, "unfallorte_dresden.csv", "14", "6", "12", START, LAST)
    off = {y: dict(zip(SEVERITIES, POLICE[y])) for y in POLICE}
    years = [y for y in range(START, LAST + 1) if y in off and (a.year == y).any()]
    a = a[a.year.isin(years)]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, g, ["id"], 100)
    p["bez"] = p["id"].map(g.set_index("id")["parent"])
    levels = []
    for key, label_, file, z, col in (("stadtbezirke-ortschaften", "Stadtbezirke and Ortschaften", "areas.geojson", g, "id"),
                                      ("stadtbezirke", "Stadtbezirke", "stadtbezirke.geojson", b, "bez")):
        codes = sorted(z["id"], key=int)
        counts = flat_counts(p, col, codes, years, USERS, SEVERITIES)
        res = z.set_index("id")["resident"]
        levels.append({"key": key, "label": label_, "file": file, "roads": {},
                       "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in codes}})
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": int(pop_year),
                        "when": f"residents with their main home in Dresden, 31 December {pop_year}"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", parent_col="parent", tolerance=15)
    write_areas(b, web / "stadtbezirke.geojson", "id", "name", tolerance=20)
    value, when = official(raw)
    tot = totals(off, a, years)
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, value, int(when[-4:]), ksi=True), pretty=True)
    state = saxony(raw)
    registered = sum(pop.values())
    write_json(web / "meta.json", meta(years, len(g), len(b), value, when, registered, pop_year, off, state), pretty=True)
    print(f"Dresden: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(g)} Stadtbezirke and Ortschaften "
          f"({outside:,} outside); fatal accidents {int(a.fatal.sum())}; police killed { {y: off[y]['fatal'] for y in years} }; "
          f"population {value:,} ({when}), register {registered:,}; Saxony's office {state}")
    report(web)


def meta(years, n, nb, value, when, registered, pop_year, off, state) -> dict:
    cav = [
        "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
        "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's totals by road user share the police's yearly counts of people out in the atlas's proportions.",
        "The totals are the Dresden police's yearly figures for the city, which leave out the motorways; the map's accidents include them.",
        f"The map's areas use the city's register of people with their main home in Dresden ({registered:,} at 31 December {pop_year}), "
        f"{round((registered / value - 1) * 100, 1)}% above the official population.",
        "District boundaries are OpenStreetMap's (the city's open data portal has none), so their edges may differ slightly from the city's own.",
        "There are no citywide traffic counts on the same basis, so the map has residents only.",
    ]
    if state and state[0] in off:
        y, f, s, l = state
        o = off[y]
        cav.insert(3, f"For {y}, the police counted {o['fatal']} deaths, {o['serious']:,} serious and {o['slight']:,} slight injuries; "
                      f"Saxony's statistics office, motorways included, {f}, {s:,} and {l:,}.")
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Dresden", "country": "Germany", "country_code": "DE", "nation": "Saxony",
        "centre": [51.0504, 13.7373], "counts": "collisions",
        "boundary": {"description": f"The City of Dresden, mapped by its 10 Stadtbezirke and {n - 10} Ortschaften",
                     "source": "OpenStreetMap contributors: administrative boundaries (admin_level 9), via the Overpass API",
                     "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": value, "year": int(when[-4:]),
                       "source": f"Statistisches Landesamt des Freistaates Sachsen, official population at {when}, as published on the city's open data portal; "
                                 f"the map's areas use the city's register ({registered:,} with their main home in Dresden)",
                       "url": DCAT.format(OFF_ID), "when": when},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police; the city's totals leave out the motorways",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete (police totals)", "serious": "UKATEGORIE 2 (map); Schwerverletzte (police totals)",
                         "slight": "UKATEGORIE 3 (map); Leichtverletzte (police totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a cyclist (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped", "Other": "other road users, such as e-scooters, buses and trams",
                     "Car occupant": "involving cars and goods vehicles only"},
        "comparable": {"ksi": None},
        "levels": [{"key": "stadtbezirke-ortschaften", "label": "Stadtbezirke and Ortschaften", "count": n,
                    "boundary": f"Dresden's 10 Stadtbezirke and {n - 10} Ortschaften"},
                   {"key": "stadtbezirke", "label": "Stadtbezirke", "count": nb,
                    "boundary": f"Dresden's {nb} Stadtbezirke, each with the Ortschaften assigned to it"}],
        "match": "Accidents placed in the Stadtbezirk or Ortschaft their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Polizeidirektion Dresden, Polizeiliche Verkehrsunfallstatistik Landeshauptstadt Dresden (press releases 270/21, 244/22, 243/25 and 247/26)",
             "url": POLICE_URL, "licence": "Published statistics (press releases)"},
            {"name": "Landeshauptstadt Dresden, Kommunale Statistikstelle: residents by Stadtteil (31 December), and the official population",
             "url": DCAT.format(EWR_ID), "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "OpenStreetMap contributors, administrative boundaries", "url": "https://www.openstreetmap.org/copyright",
             "licence": "Open Database Licence (ODbL)"},
            {"name": "Statistisches Landesamt des Freistaates Sachsen, table 46241-003Z (latest year, cross-check)", "url": SAXONY.format(AGS),
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas), Polizeidirektion Dresden, Landeshauptstadt Dresden and © OpenStreetMap contributors.",
        "caveats": cav,
    }


if __name__ == "__main__":
    build()
