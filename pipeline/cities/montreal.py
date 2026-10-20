"""Montréal from the city's open collision data (police reports filed with the SAAQ), by borough (arrondissement),
with 2021 Census residents. Injuries aren't split by road user and severity together, so the map shows deaths.

    .venv/bin/python -m pipeline.cities.montreal
"""
from __future__ import annotations

import re

import geopandas as gpd
import pandas as pd

from ..common import canada
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch, get_json
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize
from .us_build import melt

SLUG, CSDUID, CMAUID, CRS, MUNI = "montreal", "2466023", "462", 32188, 66023
CKAN = "https://donnees.montreal.ca/api/3/action/package_show"


def package(pid: str) -> dict:
    return get_json(CKAN, {"id": pid})["result"]


def main() -> None:
    raw, _, web = dirs(SLUG)
    pkg = package("collisions-routieres")
    notes = re.sub(r"\s+", " ", pkg.get("notes") or "")
    days30 = bool(re.search(r"30 jours", notes))
    csv = fetch(next(r["url"] for r in pkg["resources"] if r["format"].upper() == "CSV"), raw / "collisions.csv")
    af = raw / "arrondissements.geojson"
    if not af.exists():
        fetch(next(r["url"] for r in package("limites-administratives-agglomeration")["resources"] if r["format"].upper() == "GEOJSON"), af)
    arr = gpd.read_file(af).to_crs(CRS)
    cols = {c.lower(): c for c in arr.columns}
    arr = arr[arr[cols["type"]].str.lower().str.startswith("arrondissement")].copy()
    arr["id"] = arr[cols.get("codeid", cols.get("code"))].astype(str)
    arr["name"] = arr[cols["nom"]]

    tracts, city, people_2021 = canada.city_tracts(CSDUID, CMAUID, CRS)
    tracts["delta"] = canada.workday_delta().reindex(tracts["CTUID"]).fillna(0).values
    pts = gpd.GeoDataFrame(tracts[["resident", "delta"]], geometry=tracts.representative_point(), crs=CRS)
    joined = gpd.sjoin(pts, arr[["id", "geometry"]], how="inner", predicate="within").groupby("id")[["resident", "delta"]].sum()
    pop, wd = joined["resident"], (joined["resident"] + joined["delta"]).clip(lower=0)
    print(f"Montréal: workday population {int(wd.sum()):,} against {int(pop.sum()):,} residents")

    c = pd.read_csv(csv, low_memory=False)
    c["year"] = pd.to_numeric(c["AN"], errors="coerce")
    c["lat"], c["lon"] = pd.to_numeric(c["LOC_LAT"], errors="coerce"), pd.to_numeric(c["LOC_LONG"], errors="coerce")
    modes = {"Pedestrian": "NB_DECES_PIETON", "Cyclist": "NB_DECES_VELO", "Motorcyclist": "NB_DECES_MOTO"}
    for col in ["NB_MORTS", *modes.values()]:
        c[col] = pd.to_numeric(c[col], errors="coerce").fillna(0)
    c["NB_DECES_AUTRES"] = (c["NB_MORTS"] - c[list(modes.values())].sum(axis=1)).clip(lower=0)
    counts_by = {**{u: {"fatal": col} for u, col in modes.items()}, "Car occupant": {"fatal": "NB_DECES_AUTRES"}}
    in_city = c[pd.to_numeric(c["CD_MUNCP"], errors="coerce") == MUNI]
    everyone = melt(in_city.assign(lat=in_city["lat"].fillna(0), lon=in_city["lon"].fillna(0)), counts_by)
    located = melt(c.dropna(subset=["year", "lat", "lon"]), counts_by)
    p, outside = points_in_areas(located, "lon", "lat", 4326, arr, ["id"], 100)
    years = list(range(int(c["year"].min()), int(c["year"].max()) + 1))
    codes = list(arr["id"])
    counts = flat_counts(p, "id", codes, years, USERS, ["fatal"])
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": ["fatal"], "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2021},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": 2021, "when": "2021 Census residents and places of work"}],
        "traffic": [],
        "levels": [{"key": "arrondissements", "label": "Boroughs", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(pop.get(k, 0)), int(wd.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(arr, web / "areas.geojson", "id", "name", tolerance=10)
    write_json(web / "summary.json", summarize(SLUG, everyone[everyone["year"].isin(years)], years, USERS, people_2021, 2021, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), people_2021, days30), pretty=True)
    print(f"Montréal: {int(p['fatal'].sum())} located deaths in {len(codes)} boroughs ({outside:,} rows outside), "
          f"{int(everyone['fatal'].sum())} in the city in all; {years[0]} to {years[-1]}; "
          f"{p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; residents {people_2021:,}; 30-day definition in notes: {days30}")
    report(web)


def meta(years: list[int], n: int, pop: int, days30: bool) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Montréal", "country": "Canada", "country_code": "CA", "nation": "Quebec",
        "centre": [45.5019, -73.5674],
        "boundary": {"description": "The City of Montréal and its 19 boroughs (not the rest of the island's municipalities)",
                     "source": "Ville de Montréal, administrative limits; Statistics Canada, 2021 census subdivision",
                     "url": "https://donnees.montreal.ca/dataset/limites-administratives-agglomeration"},
        "population": {"value": pop, "year": 2021, "source": "Statistics Canada, 2021 Census, City of Montréal census subdivision",
                       "url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810000201"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": ("Died within 30 days of the collision" if days30 else
                      "Killed, as the police report to the SAAQ records it; the data don't say how long after a collision a death counts"),
            "fatal_days": 30 if days30 else None,
            "reported": "Collisions reported to the police in Montréal (SAAQ police reports, published by the city)",
        },
        "severity_map": {"fatal": "NB_MORTS and the deaths by road user"},
        "user_map": {"Pedestrian": "NB_DECES_PIETON", "Cyclist": "NB_DECES_VELO", "Motorcyclist": "NB_DECES_MOTO",
                     "Car occupant": "every other death: occupants of cars, trucks and buses, which the data don't separate"},
        "comparable": {"ksi": None},
        "levels": [{"key": "arrondissements", "label": "Boroughs", "count": n, "boundary": "The city's 19 boroughs (arrondissements)"}],
        "match": "Collisions placed in the borough their coordinates fall in (within 100 m of an edge)",
        "sources": [
            *canada.WORKDAY_SOURCES,
            {"name": "Ville de Montréal, Collisions routières", "url": "https://donnees.montreal.ca/dataset/collisions-routieres",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "Ville de Montréal, Limites administratives de l'agglomération", "url": "https://donnees.montreal.ca/dataset/limites-administratives-agglomeration",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "Statistics Canada, 2021 Census population (tables 98-10-0002 and 98-10-0015) and cartographic boundary files",
             "url": "https://www150.statcan.gc.ca/", "licence": "Statistics Canada Open Licence"},
        ],
        "attribution": "Ville de Montréal (CC BY 4.0); Statistics Canada (Statistics Canada Open Licence).",
        "caveats": [
            "Montréal's data give deaths and injuries for pedestrians, cyclists and motorcyclists, but don't split injuries by how serious they were, so the map shows deaths only.",
            "Deaths of people in cars, trucks and buses can't be told apart, so they're all counted as car occupants.",
            canada.WORKDAY_CAVEAT,
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    main()
