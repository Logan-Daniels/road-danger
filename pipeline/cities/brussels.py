"""Brussels (the Brussels-Capital Region's 19 communes) from Statbel's geolocated road accidents with casualties,
2017 to 2024, with the people killed (within 30 days), seriously and slightly injured each year from Statbel's own
figures for the region, residents from Statbel's population by commune (1 January 2025) and the communes' boundaries
from OpenStreetMap.

    .venv/bin/python -m pipeline.cities.brussels
"""
from __future__ import annotations

import json
import zipfile

import geopandas as gpd
import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch
from ..common.geo import points_in_areas
from ..common.germany import _rings, overpass
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .cologne import totals

SLUG = "brussels"
SB = "https://statbel.fgov.be/sites/default/files/files/opendata"
MAP = f"{SB}/Accident_XY/OPENDATA_MAP_2017-2024.zip"
MAP_PAGE = "https://statbel.fgov.be/en/open-data/geolocation-road-traffic-accidents-2017-2024"
POP = f"{SB}/bevolking%20naar%20woonplaats%2C%20nationaliteit%20burgelijke%20staat%20%2C%20leeftijd%20en%20geslacht/TF_SOC_POP_STRUCT_2025.zip"
POP_PAGE = "https://statbel.fgov.be/en/open-data/population-place-residence-nationality-marital-status-age-and-sex-13"
VICTIMS_PAGE = "https://bestat.statbel.fgov.be/bestat/crosstable.xhtml?view=5f1235c3-fa23-4878-a26c-c1a753bdd2cd"
# Statbel: people killed within 30 days, seriously injured and slightly injured in the Brussels-Capital Region
OFFICIAL = {2017: (24, 194, 4384), 2018: (21, 176, 4334), 2019: (20, 178, 4401), 2020: (16, 159, 3552),
            2021: (8, 136, 3972), 2022: (24, 204, 4645), 2023: (6, 157, 4224), 2024: (11, 191, 4110)}
CLASS = {1: "fatal", 2: "fatal", 3: "serious", 4: "slight"}  # killed at the scene; died within 30 days; serious; slight
COLS = ["DT_YEAR_COLLISION", "CD_NIS", "MS_X_COORD", "MS_Y_COORD", "CD_CLASS_ACCIDENTS", "TX_ROAD_USR_TYPE1_FR",
        "TX_ROAD_USR_TYPE2_FR", "TX_MUNTY_COLLISION_FR"]
CRS = 31370  # Belgian Lambert 72, the file's coordinates


def accidents(raw) -> pd.DataFrame:
    cut = raw / "brussels_accidents.parquet"
    if not cut.exists():
        z = fetch(MAP, raw / "OPENDATA_MAP_2017-2024.zip")
        with zipfile.ZipFile(z) as f:
            d = pd.read_csv(f.open("OPENDATA_MAP_2017-2024.txt"), sep="|", encoding="utf-8-sig", usecols=COLS, low_memory=False)
        d = d[d["CD_NIS"].between(21001, 21019)].copy()
        for c in ("MS_X_COORD", "MS_Y_COORD"):
            d[c] = pd.to_numeric(d[c].astype(str).str.replace(",", "."), errors="coerce")
        d.to_parquet(cut, index=False)
        z.unlink()
    a = pd.read_parquet(cut)
    a["year"] = a["DT_YEAR_COLLISION"].astype(int)
    sev = a["CD_CLASS_ACCIDENTS"].map(CLASS)
    for s in SEVERITIES:
        a[s] = (sev == s).astype(int)
    kinds = (a["TX_ROAD_USR_TYPE1_FR"].fillna("") + "|" + a["TX_ROAD_USR_TYPE2_FR"].fillna("")).str.lower()
    a["road_user"] = "Car occupant"
    a.loc[kinds.str.contains("autres"), "road_user"] = "Other"  # mostly e-scooters and other light vehicles
    a.loc[kinds.str.contains("motocyclette|cyclomoteur"), "road_user"] = "Motorcyclist"
    a.loc[kinds.str.contains("bicyclette"), "road_user"] = "Cyclist"
    a.loc[kinds.str.contains("piéton"), "road_user"] = "Pedestrian"
    return a


def communes(raw) -> gpd.GeoDataFrame:
    q = ('[out:json][timeout:180];area["ref:INS"="04000"]["boundary"="administrative"]->.a;'
         'relation(area.a)["boundary"="administrative"]["admin_level"="8"];out geom;')
    rows = []
    for e in overpass(q, raw / "osm_brussels_communes.json").get("elements", []):
        if e.get("type") != "relation" or not e.get("tags", {}).get("ref:INS"):
            continue
        shell, hole = _rings(e.get("members", []), "outer"), _rings(e.get("members", []), "inner")
        geom = shell.difference(hole) if hole is not None and not hole.is_empty else shell
        t = e["tags"]
        rows.append({"id": t["ref:INS"], "name": t.get("name:fr") or t.get("name"), "geometry": geom})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    return g


def build() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    a = accidents(raw)
    years = [y for y in sorted(OFFICIAL) if (a.year == y).any()]
    a = a[a.year.isin(years)]
    g = communes(raw)
    with zipfile.ZipFile(fetch(POP, raw / "TF_SOC_POP_STRUCT_2025.zip")) as f:
        p = pd.read_csv(f.open("TF_SOC_POP_STRUCT_2025.txt"), sep="|", encoding="utf-8-sig", usecols=["CD_REFNIS", "MS_POPULATION"])
    pop = p[p["CD_REFNIS"].between(21001, 21019)].groupby("CD_REFNIS")["MS_POPULATION"].sum()
    pop.index = pop.index.astype(str)
    g["resident"] = g["id"].map(pop).fillna(0).astype(int)
    placed = a.dropna(subset=["MS_X_COORD", "MS_Y_COORD"])
    pts, outside = points_in_areas(placed, "MS_X_COORD", "MS_Y_COORD", CRS, g[["id", "geometry"]], ["id"], 100)
    ids = sorted(g["id"])
    counts = flat_counts(pts, "id", ids, years, USERS, SEVERITIES)
    res = g.set_index("id")["resident"]
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2025, "when": "1 January 2025 (Statbel)"}],
        "traffic": [], "levels": [{"key": "commune", "label": "Communes", "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    off = {y: dict(zip(SEVERITIES, OFFICIAL[y])) for y in years}
    tot = totals(off, a, years)
    total = int(res.sum())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, 2025, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, total, len(a), len(placed)), pretty=True)
    print(f"Brussels: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(placed):,} with coordinates, {len(pts):,} placed in "
          f"{len(g)} communes ({outside:,} outside); users {a.groupby('road_user').size().to_dict()}; fatal accidents "
          f"{int(a.fatal.sum())} against {sum(OFFICIAL[y][0] for y in years)} people killed; residents {total:,}")
    report(web)


def meta(years, pop, n, placed) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Brussels", "country": "Belgium", "country_code": "BE",
        "centre": [50.8466, 4.3528], "counts": "collisions",
        "boundary": {"description": "The Brussels-Capital Region, mapped by its 19 communes",
                     "source": "OpenStreetMap's administrative boundaries (admin level 8)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": 2025, "source": "Statbel, population by place of residence, 1 January 2025", "url": POP_PAGE,
                       "when": "1 January 2025"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died at the scene or within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: in hospital for more than 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Road accidents with casualties on public roads, recorded by the police and completed by Statbel",
            "map": "The map counts accidents, each by its worst injury; the region's totals count people",
        },
        "severity_map": {"fatal": "CD_CLASS_ACCIDENTS 1 and 2 (killed, mortally injured)", "serious": "CD_CLASS_ACCIDENTS 3",
                         "slight": "CD_CLASS_ACCIDENTS 4"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a bicycle (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped", "Other": "involving another light vehicle, such as an e-scooter",
                     "Car occupant": "every other accident: cars, vans, lorries and buses", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "commune", "label": "Communes", "count": 19, "boundary": "The Brussels-Capital Region's 19 communes (OpenStreetMap)"}],
        "match": "Accidents placed in the commune their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statbel, geolocation of road traffic accidents 2017 to 2024", "url": MAP_PAGE, "licence": "Licence Ouverte / Open Licence (Statbel open data)"},
            {"name": "Statbel, people killed, seriously and slightly injured in road accidents, by region", "url": VICTIMS_PAGE, "licence": "Statbel open data"},
            {"name": "Statbel, population by place of residence, 1 January 2025", "url": POP_PAGE, "licence": "Statbel open data"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "Statbel (Directorate-General Statistics, Statistics Belgium) and © OpenStreetMap contributors.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            f"Statbel's file names the two main parties in each accident, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other light vehicles, then car occupant. {n - placed:,} of the {n:,} accidents have no coordinates and are left off the map, but not out of the totals.",
            "The region's yearly totals are Statbel's people killed and injured, shared out by road user in the proportions of the accidents.",
            "Commune populations are the residents on 1 January 2025, used for every year.",
            "There are no region-wide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
