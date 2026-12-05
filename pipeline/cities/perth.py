"""Perth (the ABS's Greater Perth) from Main Roads Western Australia's crash information for the last five years,
by the ABS's 2021 statistical area 2 (SA2) units, with the ABS's estimated resident population.

Main Roads' open layer has one row per crash with its severity (fatal, hospital, medical, property damage) and the
number of pedestrians, bicycles and motorcycles involved, but not how many people were hurt, so, as for the Dutch and
German cities, the map and the totals count crashes, each by its worst outcome and given to its most vulnerable party.

    .venv/bin/python -m pipeline.cities.perth
"""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from ..common import abs as absau
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import arcgis
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .brisbane import layer, population

SLUG, CRS, GCCSA = "perth", 7850, "5GPER"  # GDA2020 / MGA zone 50; Greater Perth
LAYER = "https://gisservices.mainroads.wa.gov.au/arcgis/rest/services/OpenData/RoadSafety_DataPortal/MapServer/2"
PAGE = "https://portal-mainroads.opendata.arcgis.com/"
SEV = {"Fatal": "fatal", "Hospital": "serious", "Medical": "slight"}


def crashes(raw) -> pd.DataFrame:
    f = raw / "crashes.csv"
    if not f.exists():
        rows = arcgis(LAYER, "SEVERITY IN ('Fatal','Hospital','Medical')")
        pd.DataFrame(rows).to_csv(f, index=False)
    c = pd.read_csv(f, low_memory=False)
    c["year"] = pd.to_datetime(c["CRASH_DATE"], format="%d/%m/%Y", errors="coerce").dt.year
    sev = c["SEVERITY"].map(SEV)
    for s in SEVERITIES:
        c[s] = (sev == s).astype(int)
    n = lambda col: pd.to_numeric(c[col], errors="coerce").fillna(0)  # noqa: E731
    c["road_user"] = "Car occupant"
    c.loc[n("TOTAL_MOTOR_CYCLE_INVOLVED") > 0, "road_user"] = "Motorcyclist"
    c.loc[n("TOTAL_BIKE_INVOLVED") > 0, "road_user"] = "Cyclist"
    c.loc[n("TOTAL_PEDESTRIANS_INVOLVED") > 0, "road_user"] = "Pedestrian"
    c["lon"], c["lat"] = pd.to_numeric(c["LONGITUDE"], errors="coerce"), pd.to_numeric(c["LATITUDE"], errors="coerce")
    return c.dropna(subset=["year"])


def areas(raw) -> gpd.GeoDataFrame:
    zf = raw / "sa2.geojson"
    if not zf.exists():
        layer("SA2", {"where": f"GCCSA_CODE_2021 = '{GCCSA}'"}).to_file(zf, driver="GeoJSON")
    z = gpd.read_file(zf).to_crs(CRS)
    code = next(c for c in z.columns if c.lower() == "sa2_code_2021")
    name = next(c for c in z.columns if c.lower() == "sa2_name_2021")
    z["id"], z["name"] = z[code].astype(str), z[name]
    return z


def build() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    z = areas(raw)
    codes = list(z["id"])
    res, pop_year = population(raw, codes)
    c = crashes(raw)
    counts_by_year = c.groupby("year").size()
    years = [int(y) for y in counts_by_year.index if counts_by_year[y] > 0.5 * counts_by_year.max()]  # drop a part-year at either end
    c = c[c.year.isin(years)]
    p, outside = points_in_areas(c.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    wd = absau.workday_sa2_2016(res)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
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
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, people, pop_year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), people, pop_year), pretty=True)
    print(f"Perth: {len(p):,} injury crashes {years[0]} to {years[-1]} placed in {len(codes)} SA2s ({outside:,} outside WA's capital area); fatal by year "
          f"{p.groupby('year').fatal.sum().astype(int).to_dict()}; residents {people:,}")
    report(web)


def meta(years, n, pop, pop_year) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Perth", "country": "Australia", "country_code": "AU", "nation": "Western Australia",
        "centre": [-31.9523, 115.8613], "counts": "collisions", "totals": "collisions",
        "boundary": {"description": "Greater Perth (the ABS's greater capital city statistical area)", "source": "Australian Bureau of Statistics, ASGS 2021",
                     "url": "https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3"},
        "population": {"value": pop, "year": pop_year, "source": f"Australian Bureau of Statistics, estimated resident population at 30 June {pop_year}, summed over the {n} SA2s in Greater Perth",
                       "url": "https://www.abs.gov.au/statistics/people/population/regional-population", "when": f"30 June {pop_year}"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Fatal crash: someone died within 30 days", "fatal_days": 30,
            "serious": "Hospital crash: someone was admitted to hospital", "slight": "Medical crash: someone needed medical treatment",
            "reported": "Crashes reported to the police and Main Roads Western Australia",
            "map": "The map and the totals count crashes, each by its worst outcome, not people",
        },
        "severity_map": {"fatal": "SEVERITY Fatal", "serious": "Hospital", "slight": "Medical"},
        "user_map": {"Pedestrian": "crashes with a pedestrian", "Cyclist": "with a bicycle (and no pedestrian)", "Motorcyclist": "with a motorcycle",
                     "Car occupant": "every other crash", "Bus passenger": "not separated", "Other": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "count": n, "boundary": "the ABS's 2021 statistical area 2 (SA2) units in Greater Perth"}],
        "match": "Crashes placed in the SA2 their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Main Roads Western Australia, Crash Information (last 5 years)", "url": PAGE, "licence": "Creative Commons Attribution 4.0"},
            {"name": "Australian Bureau of Statistics, ASGS 2021 boundaries and estimated resident population by SA2", "url": "https://www.abs.gov.au/", "licence": "Creative Commons Attribution 4.0"},
            *absau.WORKDAY_SOURCES_2016,
        ],
        "attribution": "Main Roads Western Australia (CC BY 4.0); Australian Bureau of Statistics (CC BY 4.0).",
        "caveats": [
            "Main Roads' open layer counts crashes, not people: a crash that killed one person and injured two counts once, as fatal, so the deaths here are fatal crashes, a little below the number of people killed.",
            "Each crash goes to its most vulnerable party: pedestrian, then cyclist, then motorcyclist, then car occupant. The layer doesn't say who was hurt.",
            "The open layer holds only the last five years, so Perth's series is short.",
            absau.WORKDAY_CAVEAT_2016,
            "There are no metro-wide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    build()
