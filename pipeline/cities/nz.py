"""New Zealand cities from Waka Kotahi's Crash Analysis System (CAS), by Stats NZ's 2023 statistical area 2 (SA2),
with 2023 Census residents and a workday population (residents, minus those who work elsewhere, plus those who come
in to work, from the 2023 Census's travel-to-work flows between SA2s). CAS counts people killed and seriously and minorly injured in each crash, but not who
they were, so the maps aren't split by road user.

    .venv/bin/python -m pipeline.cities.nz auckland wellington
"""
from __future__ import annotations

import sys

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA, arcgis, get_json
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, dirs
from ..common.summary import summarize

CAS = "https://services.arcgis.com/CXBb7LAjgIIdcsPt/arcgis/rest/services/CAS_Data_Public/FeatureServer/0"
SA2 = "https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/2023_Census_population_change_by_SA2/FeatureServer/1"
SEARCH = "https://www.arcgis.com/sharing/rest/search"
FLOWS = "https://www.arcgis.com/sharing/rest/content/items/fedc12523d4f4da08f094cf13bb21807/data"  # 2023 Census main means of travel to work by SA2
FLOWS_PAGE = "https://www.arcgis.com/home/item.html?id=fedc12523d4f4da08f094cf13bb21807"
USERS, START, CRS = ["Other"], 2010, 2193
CITIES = {"auckland": {"name": "Auckland", "tla": "Auckland", "centre": [-36.8485, 174.7633], "council": "Auckland Council"},
          "wellington": {"name": "Wellington", "tla": "Wellington City", "centre": [-41.2865, 174.7762], "council": "Wellington City Council"},
          "christchurch": {"name": "Christchurch", "tla": "Christchurch City", "centre": [-43.5321, 172.6362], "council": "Christchurch City Council"}}


def geojson(layer: str, where: str, page: int = 500) -> gpd.GeoDataFrame:
    feats, offset = [], 0
    while True:
        r = requests.get(layer + "/query", headers=UA, timeout=300, params={"where": where, "outFields": "*", "f": "geojson", "outSR": 4326,
                         "resultOffset": offset, "resultRecordCount": page, "maxAllowableOffset": 0.00005})
        r.raise_for_status()
        got = r.json().get("features", [])
        feats += got
        if len(got) < page:
            return gpd.GeoDataFrame.from_features(feats, crs=4326)
        offset += len(got)


def ta_boundary(name: str) -> gpd.GeoDataFrame:
    """A territorial authority's 2023 boundary from Stats NZ's ArcGIS layers."""
    hits = get_json(SEARCH, {"q": 'owner:StatsNZGeospatial AND title:"Territorial Authority 2023"', "f": "json", "num": 10})["results"]
    url = next(h["url"] for h in hits if h.get("type") == "Feature Service" and "clipped" not in h["title"].lower())
    lid = get_json(url, {"f": "json"})["layers"][0]["id"]
    return geojson(f"{url}/{lid}", f"TA2023_V1_00_NAME = '{name}'")


def commuting() -> tuple[pd.Series, pd.Series]:
    """People leaving each SA2 for work and people arriving to work in each SA2, 2023 Census (stated means of travel).
    Stats NZ suppresses small flows (-999), which count as none; people who work at home stay where they are."""
    f = dirs("nz")[0] / "travel_to_work_sa2_2023.csv"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(FLOWS, headers=UA, timeout=600)
        r.raise_for_status()
        f.write_bytes(r.content)
    d = pd.read_csv(f, usecols=["SA22023_V1_00_usual_residence_address", "SA22023_V1_00_workplace_address", "2023_Total_stated"],
                    dtype={"SA22023_V1_00_usual_residence_address": str, "SA22023_V1_00_workplace_address": str})
    d["n"] = pd.to_numeric(d["2023_Total_stated"], errors="coerce").where(lambda v: v >= 0, 0).fillna(0)
    return d.groupby("SA22023_V1_00_usual_residence_address").n.sum(), d.groupby("SA22023_V1_00_workplace_address").n.sum()


def build(slug: str) -> None:
    cfg = CITIES[slug]
    raw, _, web = dirs(slug)
    zf = raw / "sa2.geojson"
    if not zf.exists():
        ta = ta_boundary(cfg["tla"]).to_crs(CRS)
        x0, y0, x1, y1 = ta.to_crs(4326).total_bounds
        r = requests.get(SA2 + "/query", headers=UA, timeout=300, params={
            "where": "1=1", "geometry": f"{x0},{y0},{x1},{y1}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
            "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "f": "geojson", "outSR": 4326, "maxAllowableOffset": 0.00005})
        r.raise_for_status()
        sa = gpd.GeoDataFrame.from_features(r.json()["features"], crs=4326).to_crs(CRS)
        sa[sa.representative_point().within(ta.union_all()).values].to_crs(4326).to_file(zf, driver="GeoJSON")
    z = gpd.read_file(zf).to_crs(CRS)
    z["id"], z["name"] = z["SA22023_V1_00"].astype(str), z["SA22023_V1_00_NAME"]
    z["resident"] = pd.to_numeric(z["VAR_1_3"], errors="coerce").clip(lower=0).fillna(0)  # 2023 Census usually resident population
    cf = raw / "crashes.csv"
    if not cf.exists():
        rows = arcgis(CAS, where=f"tlaName = '{cfg['tla']}' AND crashYear >= {START} AND (fatalCount > 0 OR seriousInjuryCount > 0 OR minorInjuryCount > 0)",
                      fields="crashYear,fatalCount,seriousInjuryCount,minorInjuryCount", geometry=True)
        pd.DataFrame(rows).to_csv(cf, index=False)
    c = pd.read_csv(cf)
    c = c.rename(columns={"crashYear": "year", "fatalCount": "fatal", "seriousInjuryCount": "serious", "minorInjuryCount": "slight", "_lon": "lon", "_lat": "lat"})
    last = int(c["year"].max()) - 1  # the latest year is still in progress
    c = c[c["year"].between(START, last)].assign(road_user="Other")
    p, outside = points_in_areas(c.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    years = list(range(START, last + 1))
    codes = list(z["id"])
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    res = z.set_index("id")["resident"]
    out, inn = commuting()
    wd = (res - out.reindex(res.index).fillna(0) + inn.reindex(res.index).fillna(0)).clip(lower=0)
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2023},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": 2023, "when": "2023 Census residents and travel to work"}],
        "traffic": [],
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(round(wd.get(k, 0)))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", tolerance=10)
    people = int(res.sum())
    write_json(web / "summary.json", summarize(slug, c, years, USERS, people, 2023, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, len(codes), people), pretty=True)
    print(f"{cfg['name']}: workday population {int(wd.sum()):,} against {int(res.sum()):,} residents")
    print(f"{cfg['name']}: {len(c):,} injury crashes {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} SA2s ({outside:,} outside); "
          f"killed {int(c['fatal'].sum())}, serious {int(c['serious'].sum())}, minor {int(c['slight'].sum())}; 2023 residents {people:,}")
    report(web)


def meta(slug: str, cfg: dict, years: list[int], n: int, pop: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "New Zealand", "country_code": "NZ", "nation": None,
        "centre": cfg["centre"],
        "boundary": {"description": f"The area governed by {cfg['council']} (territorial authority {cfg['tla']})",
                     "source": "Stats NZ, Territorial Authority 2023 and Statistical Area 2 2023", "url": "https://datafinder.stats.govt.nz/"},
        "population": {"value": pop, "year": 2023, "source": f"Stats NZ, 2023 Census usually resident population, summed over the {n} SA2s in {cfg['tla']}",
                       "url": "https://www.stats.govt.nz/"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash", "fatal_days": 30,
            "serious": "Serious injury: fractures, concussion, internal injuries, crushing, severe cuts, or any injury needing a stay in hospital (CAS)",
            "slight": "Minor injury", "reported": "Crashes reported to the police, as recorded in Waka Kotahi's Crash Analysis System",
        },
        "severity_map": {"fatal": "fatalCount", "serious": "seriousInjuryCount", "slight": "minorInjuryCount"},
        "user_map": {"Other": "everyone: CAS counts the people hurt in each crash, but not who they were"},
        "comparable": {"ksi": None},
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "count": n, "boundary": "Stats NZ's 2023 statistical area 2 (SA2) units"}],
        "match": "Crashes placed in the SA2 their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Waka Kotahi NZ Transport Agency, Crash Analysis System (CAS) data", "url": CAS.rsplit("/", 1)[0],
             "licence": "Creative Commons Attribution 4.0 International"},
            {"name": "Stats NZ, 2023 Census population change by SA2, and Territorial Authority 2023 boundaries", "url": "https://www.stats.govt.nz/",
             "licence": "Creative Commons Attribution 4.0 International"},
            {"name": "Stats NZ, 2023 Census main means of travel to work by SA2", "url": FLOWS_PAGE, "licence": "Creative Commons Attribution 4.0 International"},
        ],
        "attribution": "Waka Kotahi NZ Transport Agency (CAS) and Stats NZ, licensed under CC BY 4.0.",
        "caveats": [
            "CAS counts the people killed and injured in each crash but not who they were, so the map can't be split by road user.",
            "Workday population is residents, minus those who travel to work in another area, plus those who travel in to work, from the 2023 Census. It counts people who stated how they got to work; Stats NZ suppresses small flows, and visitors and students aren't included.",
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
