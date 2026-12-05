"""Tallinn from the Transport Administration's data on road accidents with casualties (Transpordiamet, from the
Police and Border Guard Board's records), 2011 onwards: each accident with its people killed and injured, the road
users involved and its coordinates, mapped by Tallinn's eight city districts (linnaosad) with Statistics Estonia's
residents on 1 January 2025.

    .venv/bin/python -m pipeline.cities.tallinn
"""
from __future__ import annotations

import json

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA, fetch
from ..common.geo import points_in_areas
from ..common.germany import _rings, overpass
from ..common.schema import SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

SLUG, CRS, SEVS = "tallinn", 3301, ["fatal", "slight"]  # L-EST97
CSV = "https://pilv.transpordiamet.ee/s/Iiee4OAYFq4lT1v/download?path=%2F&files=lo_2011_2026.csv"
PAGE = "https://andmed.eesti.ee/datasets/inimkannatanutega-liiklusonnetuste-andmed"
POP = "https://andmed.stat.ee/api/v1/en/stat/RV0240"
POP_PAGE = "https://andmed.stat.ee/en/stat/rahvastik__rahvastikunaitajad-ja-koosseis__rahvaarv-ja-rahvastiku-koosseis/RV0240"
POP_YEAR = "2025"
# Statistics Estonia's codes for the districts, by the first word of OpenStreetMap's names
DISTRICTS = {"Haabersti": "176", "Kesklinna": "298", "Kristiine": "339", "Lasnamäe": "387", "Mustamäe": "482", "Nõmme": "524",
             "Pirita": "596", "Põhja-Tallinna": "614"}
FLAGS = [("Jalakäija osalusel", "Pedestrian"), ("Jalgratturi osalusel", "Cyclist"), ("Kergliikurijuhi osalusel", "Other"),
         ("Mootorratturi osalusel", "Motorcyclist"), ("Mopeedijuhi osalusel", "Motorcyclist")]  # most vulnerable first


def accidents(raw) -> pd.DataFrame:
    d = pd.read_csv(fetch(CSV, raw / "lo_2011_2026.csv"), sep=";", low_memory=False)
    d = d[d["Omavalitsus"].astype(str).str.strip() == "Tallinn"].copy()
    d["year"] = pd.to_datetime(d["Toimumisaeg"], errors="coerce").dt.year
    d["fatal"] = pd.to_numeric(d["Hukkunuid"], errors="coerce").fillna(0)
    d["slight"] = pd.to_numeric(d["Vigastatuid"], errors="coerce").fillna(0)
    d["road_user"] = "Car occupant"
    for col, user in reversed(FLAGS):  # the most vulnerable party wins, so it's applied last
        d.loc[pd.to_numeric(d[col], errors="coerce").fillna(0) > 0, "road_user"] = user
    d["x"] = pd.to_numeric(d["Y koordinaat"], errors="coerce")  # the file's X is northing and Y easting
    d["y"] = pd.to_numeric(d["X koordinaat"], errors="coerce")
    return d


def districts(raw) -> gpd.GeoDataFrame:
    q = ('[out:json][timeout:180];area["name"="Tallinn"]["boundary"="administrative"]["admin_level"="7"]->.a;'
         'relation(area.a)["boundary"="administrative"]["admin_level"="9"];out geom;')
    rows = []
    for e in overpass(q, raw / "osm_linnaosad.json").get("elements", []):
        if e.get("type") != "relation":
            continue
        name = e["tags"].get("name", "")
        code = DISTRICTS.get(name.split()[0])
        if not code:
            continue
        shell, hole = _rings(e.get("members", []), "outer"), _rings(e.get("members", []), "inner")
        rows.append({"id": code, "name": name.replace("Kesklinna", "Kesklinn").replace("Põhja-Tallinna", "Põhja-Tallinn").replace(" linnaosa", ""),
                     "geometry": shell.difference(hole) if hole is not None and not hole.is_empty else shell})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    dest = raw / f"rv0240_{POP_YEAR}.json"
    if not dest.exists():
        q = {"query": [{"code": "Sugu", "selection": {"filter": "item", "values": ["1"]}},
                       {"code": "Elukoht", "selection": {"filter": "item", "values": list(DISTRICTS.values())}},
                       {"code": "Aasta", "selection": {"filter": "item", "values": [POP_YEAR]}},
                       {"code": "Vanus", "selection": {"filter": "item", "values": ["000"]}}], "response": {"format": "json"}}
        r = requests.post(POP, json=q, headers=UA, timeout=120)
        r.raise_for_status()
        dest.write_text(r.text)
    d = json.loads(dest.read_text())
    cols = [c["code"] for c in d["columns"]]
    pop = {dict(zip(cols, x["key"]))["Elukoht"]: int(float(x["values"][0])) for x in d["data"]}
    g["resident"] = g["id"].map(pop).fillna(0).astype(int)
    return g


def main() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    a = accidents(raw)
    # the latest year is still in progress; 2011, the file's first year, holds about a third of the city's usual
    # accidents (146 against 433 in 2012, and Tartu's likewise), so the series starts in 2012
    years = [y for y in range(2012, int(a.year.max())) if (a.year == y).any()]
    a = a[a.year.isin(years)]
    g = districts(raw)
    pts, outside = points_in_areas(a.dropna(subset=["x", "y"]), "x", "y", CRS, g[["id", "geometry"]], ["id"], 150)
    ids = sorted(g["id"])
    counts = flat_counts(pts, "id", ids, years, USERS, SEVS)
    res = g.set_index("id")["resident"]
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": int(POP_YEAR), "when": f"1 January {POP_YEAR} (Statistics Estonia)"}],
        "traffic": [], "levels": [{"key": "linnaosa", "label": "City districts", "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    tot = a.groupby(["year", "road_user"])[SEVS].sum().reset_index()
    total = int(res.sum())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, int(POP_YEAR), ksi=False), pretty=True)
    placed = float(pts.fatal.sum() + pts.slight.sum()) / float(a.fatal.sum() + a.slight.sum()) * 100
    write_json(web / "meta.json", meta(years, total, placed), pretty=True)
    print(f"Tallinn: {len(a):,} accidents {years[0]} to {years[-1]}, {len(pts):,} placed ({outside:,} outside, {placed:.1f}% of casualties); "
          f"killed by year {a.groupby('year').fatal.sum().astype(int).to_dict()}; residents {total:,}")
    report(web)


def meta(years, pop, placed) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Tallinn", "country": "Estonia", "country_code": "EE",
        "centre": [59.4370, 24.7536], "counts": "people",
        "boundary": {"description": "The City of Tallinn, mapped by its eight city districts (linnaosad)",
                     "source": "OpenStreetMap's administrative boundaries (admin level 9)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": int(POP_YEAR), "source": f"Statistics Estonia, RV0240: population by place of residence, 1 January {POP_YEAR}",
                       "url": POP_PAGE, "when": f"1 January {POP_YEAR}"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed: died within 30 days of the accident", "fatal_days": 30,
            "slight": "Injured: everyone hurt but not killed (the open file doesn't separate serious injuries)",
            "reported": "Road accidents with casualties recorded by the Police and Border Guard Board, compiled by the Transport Administration",
        },
        "severity_map": {"fatal": "Hukkunuid", "slight": "Vigastatuid"},
        "user_map": {"Pedestrian": "accidents with a pedestrian", "Cyclist": "with a cyclist (and no pedestrian)",
                     "Other": "with a light electric vehicle, such as an e-scooter", "Motorcyclist": "with a motorcycle or moped",
                     "Car occupant": "every other accident (cars, buses, lorries)", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "linnaosa", "label": "City districts", "count": 8, "boundary": "Tallinn's eight linnaosad (OpenStreetMap)"}],
        "match": "Each accident's casualties placed in the district its coordinates fall in (within 150 m of an edge)",
        "sources": [
            {"name": "Transpordiamet, Inimkannatanutega liiklusõnnetuste andmed (data on road accidents with casualties), 2011 to 2026", "url": PAGE, "licence": "CC BY 3.0"},
            {"name": f"Statistics Estonia, RV0240: population by sex, age and place of residence, 1 January {POP_YEAR}", "url": POP_PAGE, "licence": "CC BY 4.0"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "Transpordiamet (CC BY 3.0); Statistics Estonia; © OpenStreetMap contributors.",
        "caveats": [
            "Accidents involving light electric vehicles, such as e-scooters, are marked only from 2021; before that they count with other road users.",
            "The file counts the people killed and injured in each accident but not who they were, so each accident's casualties go to its most vulnerable party: pedestrian, then cyclist, then e-scooter or other light vehicle, then motorcyclist or moped rider, then car occupant.",
            f"{placed:.0f}% of the casualties have coordinates inside a district; the rest count in the totals but not on the map.",
            f"District populations are the residents on 1 January {POP_YEAR}, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    main()
