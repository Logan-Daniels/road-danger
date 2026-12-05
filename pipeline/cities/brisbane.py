"""Brisbane and the Gold Coast from Queensland's road crash data (Transport and Main Roads), by the ABS's 2021
statistical area 2 (SA2) units inside each council's area, with the ABS's estimated resident population. The data count the people killed, admitted
to hospital, medically treated and with minor injuries in each crash, but not who they were, so, as for New Zealand,
the map isn't split by road user.

The portal's file downloads sit behind a bot check, so crashes come through its CKAN datastore SQL API instead.

    .venv/bin/python -m pipeline.cities.brisbane brisbane goldcoast
"""
from __future__ import annotations

import io
import sys

import geopandas as gpd
import pandas as pd
import requests

from ..common import abs as absau
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, dirs
from ..common.summary import summarize

START, LAST, CRS = 2010, 2025, 7856  # GDA2020 / MGA zone 56
CITIES = {
    "brisbane": {"name": "Brisbane", "qld_lga": "Brisbane City", "abs_lga": "Brisbane", "council": "Brisbane City Council",
                 "area": "Brisbane City", "centre": [-27.4698, 153.0251]},
    "goldcoast": {"name": "Gold Coast", "qld_lga": "Gold Coast City", "abs_lga": "Gold Coast", "council": "the City of Gold Coast",
                  "area": "the City of Gold Coast", "centre": [-28.0167, 153.4000]},
}
USERS = ["Other"]
SQL = "https://www.data.qld.gov.au/api/3/action/datastore_search_sql"
CRASHES = "e88943c0-5968-4972-a15f-38e120d72ec0"  # Road crash locations, Crash data from Queensland roads
DATASET = "https://www.data.qld.gov.au/dataset/crash-data-from-queensland-roads"
ASGS = "https://geo.abs.gov.au/arcgis/rest/services/ASGS2021"
ERP = "https://data.api.abs.gov.au/rest/data/ABS,ABS_ANNUAL_ERP_ASGS2021,1.2.0/all"


def crashes(path, lga: str) -> pd.DataFrame:
    if not path.exists():
        cols = ('"Crash_Year", "Crash_Longitude", "Crash_Latitude", "Loc_ABS_Statistical_Area_2", "Count_Casualty_Fatality", '
                '"Count_Casualty_Hospitalised", "Count_Casualty_MedicallyTreated", "Count_Casualty_MinorInjury"')
        where = (f"\"Loc_Local_Government_Area\" = '{lga}' AND \"Crash_Severity\" <> 'Property damage only' "
                 f"AND \"Crash_Year\"::int BETWEEN {START} AND {LAST}")
        frames, offset = [], 0
        while True:
            q = f'SELECT {cols} FROM "{CRASHES}" WHERE {where} ORDER BY "_id" LIMIT 20000 OFFSET {offset}'
            r = requests.get(SQL, params={"sql": q}, headers=UA, timeout=300)
            r.raise_for_status()
            got = r.json()["result"]["records"]
            frames.append(pd.DataFrame(got))
            if len(got) < 20000:
                break
            offset += len(got)
        pd.concat(frames).to_csv(path, index=False)
    c = pd.read_csv(path)
    num = lambda s: pd.to_numeric(s, errors="coerce").fillna(0)
    return pd.DataFrame({"year": num(c.Crash_Year).astype(int), "lon": pd.to_numeric(c.Crash_Longitude, errors="coerce"),
                         "lat": pd.to_numeric(c.Crash_Latitude, errors="coerce"), "fatal": num(c.Count_Casualty_Fatality),
                         "serious": num(c.Count_Casualty_Hospitalised),
                         "slight": num(c.Count_Casualty_MedicallyTreated) + num(c.Count_Casualty_MinorInjury), "road_user": "Other"})


def layer(name: str, params: dict) -> gpd.GeoDataFrame:
    r = requests.get(f"{ASGS}/{name}/MapServer/0/query", headers=UA, timeout=300,
                     params={"outFields": "*", "f": "geojson", "outSR": 4326, "maxAllowableOffset": 0.00005, **params})
    r.raise_for_status()
    return gpd.GeoDataFrame.from_features(r.json()["features"], crs=4326)


def areas(raw, abs_lga: str) -> gpd.GeoDataFrame:
    zf = raw / "sa2.geojson"
    if not zf.exists():
        lga = layer("LGA", {"where": f"LGA_NAME_2021 = '{abs_lga}'"}).to_crs(CRS)
        x0, y0, x1, y1 = lga.to_crs(4326).total_bounds
        sa = layer("SA2", {"where": "1=1", "geometry": f"{x0},{y0},{x1},{y1}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                           "spatialRel": "esriSpatialRelIntersects"}).to_crs(CRS)
        sa[sa.representative_point().within(lga.union_all()).values].to_crs(4326).to_file(zf, driver="GeoJSON")
    z = gpd.read_file(zf).to_crs(CRS)
    code = next(c for c in z.columns if c.lower() == "sa2_code_2021")
    name = next(c for c in z.columns if c.lower() == "sa2_name_2021")
    z["id"], z["name"] = z[code].astype(str), z[name]
    return z


def population(raw, codes: list[str]) -> tuple[pd.Series, int]:
    pf = raw / "erp_sa2.csv"
    if not pf.exists():
        r = requests.get(ERP, params={"startPeriod": 2023}, headers={**UA, "Accept": "application/vnd.sdmx.data+csv;labels=both"}, timeout=600)
        r.raise_for_status()
        pf.write_bytes(r.content)
    e = pd.read_csv(pf, dtype=str)
    col = lambda prefix: next(c for c in e.columns if c.startswith(prefix))
    region, kind, period, value = col("ASGS_2021"), col("REGION_TYPE"), col("TIME_PERIOD"), col("OBS_VALUE")
    keep = e[kind].str.startswith("SA2")
    if any(c.startswith("MEASURE") for c in e.columns):
        keep &= e[col("MEASURE")].str.startswith("ERP")
    e = e[keep].assign(code=lambda d: d[region].str.split(":").str[0].str.strip(),
                       year=lambda d: d[period].str[:4].astype(int), value=lambda d: pd.to_numeric(d[value], errors="coerce"))
    latest = int(e.year.max())
    s = e[e.year == latest].set_index("code").value
    return s.reindex(codes).fillna(0), latest


def build(slug: str) -> None:
    cfg = CITIES[slug]
    raw, _, web = dirs(slug)
    raw.mkdir(parents=True, exist_ok=True)
    z = areas(raw, cfg["abs_lga"])
    codes = list(z["id"])
    res, pop_year = population(raw, codes)
    c = crashes(raw / "crashes.csv", cfg["qld_lga"])
    years = list(range(START, LAST + 1))
    per = c.groupby("year").size()
    if len(years) > 1 and per.get(years[-1], 0) < 0.75 * per.get(years[-2], 1):  # Queensland publishes a part year first
        print(f"  {years[-1]} has {per.get(years[-1], 0):,} crashes against {per.get(years[-2], 0):,} in {years[-2]}: a part year, left out")
        years = years[:-1]
        c = c[c.year.isin(years)]
    p, outside = points_in_areas(c.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    wd = absau.workday_sa2_2016(res)
    print(f"{slug}: workday population {int(wd.sum()):,} against {int(res.sum()):,} residents")
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"ABS estimated resident population, June {pop_year}"},
                       {"key": "w", "label": "Workday population", "per": 10_000, "year": 2016, "when": f"2016 Census place of work, on 2021 areas, with June {pop_year} residents"}],
        "traffic": [],
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(wd.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", tolerance=10)
    people = int(res.sum())
    write_json(web / "summary.json", summarize(slug, c, years, USERS, people, pop_year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, len(codes), people, pop_year), pretty=True)
    print(f"{cfg['name']}: {len(c):,} injury crashes {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} SA2s ({outside:,} outside); "
          f"killed {int(c['fatal'].sum())}, hospitalised {int(c['serious'].sum())}, other injuries {int(c['slight'].sum())}; residents {people:,} ({pop_year})")
    report(web)


def meta(slug: str, cfg: dict, years: list[int], n: int, pop: int, pop_year: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "Australia", "country_code": "AU", "nation": "Queensland",
        "centre": cfg["centre"],
        "boundary": {"description": f"The area governed by {cfg['council']} (the ABS's local government area '{cfg['abs_lga']}')",
                     "source": "Australian Bureau of Statistics, ASGS Edition 3 (2021): local government areas and statistical area 2 units",
                     "url": "https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3"},
        "population": {"value": pop, "year": pop_year,
                       "source": f"Australian Bureau of Statistics, estimated resident population at 30 June {pop_year}, summed over the {n} SA2s in {cfg['area']}",
                       "url": "https://www.abs.gov.au/statistics/people/population/regional-population", "when": f"June {pop_year} estimate"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash", "fatal_days": 30,
            "serious": "Admitted to hospital", "slight": "Medically treated or with a minor injury",
            "reported": "Crashes on public roads reported to the Queensland Police Service, in the Queensland Road Crash Database",
        },
        "severity_map": {"fatal": "Count_Casualty_Fatality", "serious": "Count_Casualty_Hospitalised",
                         "slight": "Count_Casualty_MedicallyTreated + Count_Casualty_MinorInjury"},
        "user_map": {"Other": "everyone: the data count the people hurt in each crash, but not who they were"},
        "comparable": {"ksi": None},
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "count": n, "boundary": f"the ABS's 2021 statistical area 2 (SA2) units inside {cfg['area']}"}],
        "match": f"Crashes in {cfg['area']} placed in the SA2 their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Department of Transport and Main Roads, Crash data from Queensland roads (road crash locations)", "url": DATASET,
             "licence": "Creative Commons Attribution 4.0 International"},
            {"name": "Australian Bureau of Statistics, ASGS Edition 3 boundaries and estimated resident population by SA2", "url": "https://www.abs.gov.au/",
             "licence": "Creative Commons Attribution 4.0 International"},
            *absau.WORKDAY_SOURCES_2016,
        ],
        "attribution": "Queensland Department of Transport and Main Roads and the Australian Bureau of Statistics, licensed under CC BY 4.0.",
        "caveats": [
            "Queensland's data count the people killed and injured in each crash but not who they were, so the map can't be split by road user.",
            "Data for the latest year are preliminary: investigations can take up to a year.",
            absau.WORKDAY_CAVEAT_2016,
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
