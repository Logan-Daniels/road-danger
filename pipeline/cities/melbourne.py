"""Melbourne (the City of Melbourne) from Victoria's road crash data (Department of Transport and Planning, DataVic),
by the city's 13 small areas, with residents from the city's own population figures.

    .venv/bin/python -m pipeline.cities.melbourne
"""
from __future__ import annotations

import geopandas as gpd
import pandas as pd

from ..common import abs as absau
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch, get_json
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, CRS, POP_YEAR = "melbourne", 28355, 2021
VIC = "https://discover.data.vic.gov.au/api/3/action/package_show"
COM = "https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets"
AREAS, POP = "small-areas-for-census-of-land-use-and-employment-clue", "city-of-melbourne-population-forecasts-by-small-area-2020-2040"
JOBS = "employment-by-block-by-clue-industry"  # Census of Land Use and Employment (CLUE), jobs by block


def clue_jobs(raw) -> tuple[pd.Series, int]:
    """Jobs by CLUE small area in the latest CLUE census year (the city surveys the CBD every year, other areas in turn)."""
    f = raw / "clue_jobs_by_small_area.csv"
    if not f.exists():
        d = get_json(f"{COM}/{JOBS}/records", {"select": "census_year,clue_small_area,sum(total_jobs_in_block) as jobs",
                                              "group_by": "census_year,clue_small_area", "limit": 100, "order_by": "census_year desc"})
        pd.DataFrame(d["results"]).to_csv(f, index=False)
    d = pd.read_csv(f)
    d["year"] = d.census_year.astype(str).str[:4].astype(int)
    d = d[d.year == d.year.max()]
    return d.set_index(d.clue_small_area.str.lower().str.replace(r"\W+", "-", regex=True)).jobs, int(d.year.max())


def road_user(p: pd.DataFrame) -> pd.Series:
    u, v = p["ROAD_USER_TYPE_DESC"].fillna("").str.lower(), p["VEHICLE_TYPE_DESC"].fillna("").str.lower()
    out = pd.Series("Car occupant", index=p.index)
    out[v.str.contains("heavy|prime mover|truck|tram|train|plant|scooter")] = "Other"
    out[v.str.contains("bus")] = "Bus passenger"
    out[v.str.contains("motor cycle|motorcycle|moped|motor scooter")] = "Motorcyclist"
    out[v.str.contains("bicycle")] = "Cyclist"
    out[u.str.contains("bicyclist|cyclist")] = "Cyclist"
    out[u.str.contains("motorcyclist|pillion")] = "Motorcyclist"  # after cyclists, since "motorcyclist" contains "cyclist"
    out[u.str.contains("e-scooter|other|not known|unknown")] = "Other"
    out[u.str.contains("pedestrian")] = "Pedestrian"
    return out


def main() -> None:
    raw, _, web = dirs(SLUG)
    res = {r["name"]: r["url"] for r in get_json(VIC, {"id": "victoria-road-crash-data"})["result"]["resources"]}
    files = {k: fetch(res[k], raw / f"{k.lower()}.csv") for k in ("Accident", "Person", "Vehicle", "Node")}
    af = fetch(f"{COM}/{AREAS}/exports/geojson", raw / "small_areas.geojson")
    areas = gpd.read_file(af).to_crs(CRS)
    areas["id"] = areas["featurenam"].str.lower().str.replace(r"\W+", "-", regex=True)
    areas["name"] = areas["featurenam"]
    pf = fetch(f"{COM}/{POP}/exports/csv?delimiter=,", raw / "population_forecasts.csv")
    pop = pd.read_csv(pf)
    global POP_YEAR
    POP_YEAR = min(sorted(pop["year"].unique()), key=lambda y: abs(int(y) - 2021))  # the census year, or the nearest forecast year
    pop = pop[pop["year"] == POP_YEAR]
    whole_city = pop["geography"].str.lower() == "city of melbourne"
    city_total, pop = pd.to_numeric(pop.loc[whole_city, "value"], errors="coerce"), pop[~whole_city]
    pop = pop[~pop["gender"].astype(str).str.lower().str.contains("total") & ~pop["age"].astype(str).str.lower().str.contains("total")]
    resident = pop.groupby(pop["geography"].str.lower().str.replace(r"\W+", "-", regex=True))["value"].sum()

    acc = pd.read_csv(files["Accident"], usecols=["ACCIDENT_NO", "ACCIDENT_DATE"], dtype=str)
    acc["year"] = pd.to_datetime(acc["ACCIDENT_DATE"], errors="coerce", dayfirst="/" in str(acc["ACCIDENT_DATE"].iloc[0])).dt.year
    node = pd.read_csv(files["Node"], usecols=["ACCIDENT_NO", "LGA_NAME", "LATITUDE", "LONGITUDE"], dtype=str).drop_duplicates("ACCIDENT_NO")
    node = node[node["LGA_NAME"].str.upper().str.strip() == "MELBOURNE"]
    per = pd.read_csv(files["Person"], usecols=["ACCIDENT_NO", "VEHICLE_ID", "INJ_LEVEL", "ROAD_USER_TYPE_DESC"], dtype=str)
    veh = pd.read_csv(files["Vehicle"], usecols=["ACCIDENT_NO", "VEHICLE_ID", "VEHICLE_TYPE_DESC"], dtype=str).drop_duplicates(["ACCIDENT_NO", "VEHICLE_ID"])
    p = per.merge(node, on="ACCIDENT_NO").merge(acc[["ACCIDENT_NO", "year"]], on="ACCIDENT_NO").merge(veh, on=["ACCIDENT_NO", "VEHICLE_ID"], how="left")
    lvl = p["INJ_LEVEL"].str.strip()
    p["fatal"], p["serious"], p["slight"] = (lvl == "1").astype(float), (lvl == "2").astype(float), (lvl == "3").astype(float)
    p = p[p[["fatal", "serious", "slight"]].sum(axis=1) > 0].copy()
    p["road_user"] = road_user(p)
    p["lat"], p["lon"] = pd.to_numeric(p["LATITUDE"], errors="coerce"), pd.to_numeric(p["LONGITUDE"], errors="coerce")
    counts_year = p.groupby("year").size()
    last = int(counts_year.index.max()) - (1 if counts_year.iloc[-1] < counts_year.median() * 0.6 else 0)
    years = list(range(int(counts_year.index.min()), last + 1))
    p = p[p["year"].isin(years)]
    placed, outside = points_in_areas(p.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, areas, ["id"], 100)
    codes = list(areas["id"])
    counts = flat_counts(placed, "id", codes, years, USERS, SEVERITIES)
    jobs, jobs_year = clue_jobs(raw)
    employed = absau.employed_in(areas, CRS)
    wd = (resident.reindex(codes).fillna(0) - employed.reindex(codes).fillna(0) + jobs.reindex(codes).fillna(0)).clip(lower=0)
    print(f"Melbourne: workday population {int(wd.sum()):,} against {int(resident.sum()):,} residents ({int(jobs.sum()):,} CLUE jobs in {jobs_year}, "
          f"{int(employed.sum()):,} employed residents in 2021); unmatched job areas {sorted(set(jobs.index) - set(codes))}")
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": POP_YEAR, "when": f"City of Melbourne estimate for {POP_YEAR}"},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": jobs_year, "when": f"CLUE {jobs_year} jobs with {POP_YEAR} residents"}],
        "traffic": [],
        "levels": [{"key": "areas", "label": "Small areas", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(resident.get(k, 0)), int(wd.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(areas, web / "areas.geojson", "id", "name", tolerance=10)
    total = int(resident.sum())
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, total, POP_YEAR, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), total), pretty=True)
    print(f"Melbourne: {len(p):,} people hurt in the City of Melbourne, {years[0]} to {years[-1]}, {len(placed):,} placed in {len(codes)} small areas "
          f"({outside:,} outside); killed {int(p['fatal'].sum())}, serious {int(p['serious'].sum())}, other {int(p['slight'].sum())}; "
          f"deaths by user {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; residents {total:,} ({len(resident)} areas)")
    report(web)


def meta(years: list[int], n: int, pop: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Melbourne", "country": "Australia", "country_code": "AU", "nation": "Victoria",
        "centre": [-37.8136, 144.9631],
        "boundary": {"description": "The City of Melbourne: the central council area (the CBD and nearby suburbs), not Greater Melbourne",
                     "source": "City of Melbourne, small areas for the Census of Land Use and Employment (CLUE)",
                     "url": "https://data.melbourne.vic.gov.au/explore/dataset/small-areas-for-census-of-land-use-and-employment-clue/"},
        "population": {"value": pop, "year": POP_YEAR, "source": f"City of Melbourne, population by small area for {POP_YEAR} (from its 2020 to 2040 forecasts)",
                       "url": "https://data.melbourne.vic.gov.au/explore/dataset/city-of-melbourne-population-forecasts-by-small-area-2020-2040/"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash", "fatal_days": 30,
            "serious": "Serious injury: taken to hospital and admitted", "slight": "Other injury",
            "reported": "Crashes reported to Victoria Police, in Victoria's road crash data",
        },
        "severity_map": {"fatal": "INJ_LEVEL 1 (fatality)", "serious": "INJ_LEVEL 2 (serious injury)", "slight": "INJ_LEVEL 3 (other injury)"},
        "user_map": {"Pedestrian": "pedestrians", "Cyclist": "bicyclists", "Motorcyclist": "motorcyclists and pillion passengers",
                     "Car occupant": "drivers and passengers of cars and every other light vehicle", "Bus passenger": "drivers and passengers of buses",
                     "Other": "heavy vehicle and tram occupants, e-scooter riders and everyone else"},
        "comparable": {"ksi": None},
        "levels": [{"key": "areas", "label": "Small areas", "count": n, "boundary": "The City of Melbourne's 13 CLUE small areas"}],
        "match": "Crashes in the City of Melbourne placed in the small area their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Victoria Department of Transport and Planning, Victoria Road Crash Data (accident, person, vehicle and node tables)",
             "url": "https://discover.data.vic.gov.au/dataset/victoria-road-crash-data", "licence": "Creative Commons Attribution 4.0 International"},
            {"name": "City of Melbourne Open Data: CLUE small areas and population forecasts by small area", "url": "https://data.melbourne.vic.gov.au/",
             "licence": "Creative Commons Attribution 4.0 International"},
            {"name": "City of Melbourne Open Data: Census of Land Use and Employment (CLUE), jobs by block",
             "url": "https://data.melbourne.vic.gov.au/explore/dataset/employment-by-block-by-clue-industry/", "licence": "Creative Commons Attribution 4.0 International"},
            absau.WORKDAY_SOURCES[1],
        ],
        "attribution": "Victoria Department of Transport and Planning and City of Melbourne, licensed under CC BY 4.0.",
        "caveats": [
            "The City of Melbourne is the small central council area, not the whole metropolitan area, and many people hurt there live elsewhere.",
            "Residents come from the city's own figures for 2021, part of its population forecasts.",
            "Workday population is residents, minus employed residents (2021 Census, shared from SA2s by area), plus the jobs the city's own Census of Land Use and Employment counts in each small area. CLUE surveys the CBD every year and other areas in turn, so some areas' jobs are a few years old.",
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    main()
