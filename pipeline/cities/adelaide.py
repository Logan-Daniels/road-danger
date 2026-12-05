"""Adelaide (the ABS's Greater Adelaide) from South Australia's road crash data (Department for Infrastructure and
Transport, data.sa.gov.au), 2016 onwards, by the ABS's 2021 statistical area 2 (SA2) units, with the ABS's estimated
resident population.

The data have one row per crash, per unit (vehicle, rider or pedestrian) and per casualty, so each person killed or
injured is counted, with their injury and the unit they were in: pedestrian, cyclist, motorcyclist, bus or other
vehicle.

    .venv/bin/python -m pipeline.cities.adelaide
"""
from __future__ import annotations

import io
import zipfile

import pandas as pd
import requests

from ..common import abs as absau
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA, fetch
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .brisbane import layer, population

SLUG, START, CRS = "adelaide", 2016, 3107  # GDA94 / SA Lambert, the crash file's coordinates
CKAN = "https://data.sa.gov.au/data/api/3/action/package_show?id=road-crash-data"
PAGE = "https://data.sa.gov.au/data/dataset/road-crash-data"
GCCSA = "4GADE"  # Greater Adelaide


def files() -> list[tuple[str, str]]:
    """The single-year files before the latest five-year file, then the five-year file (newest data)."""
    res = requests.get(CKAN, headers=UA, timeout=120).json()["result"]["resources"]
    five = [r for r in res if "(5 years)" in (r.get("name") or "")]
    latest = max(five, key=lambda r: r["name"])
    first = int(latest["name"].split("Data ")[1][:4])
    singles = [r for r in res if (r.get("name") or "").strip()[-4:].isdigit() and "to" not in r["name"]
               and START <= int(r["name"].strip()[-4:]) < first]
    return [(r["name"], r["url"]) for r in sorted(singles, key=lambda r: r["name"])] + [(latest["name"], latest["url"])]


def tables(raw) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    crash, units, cas = [], [], []
    for name, url in files():
        z = fetch(url, raw / url.rsplit("/", 1)[-1])
        with zipfile.ZipFile(z) as f:
            for n in f.namelist():
                t = pd.read_csv(io.BytesIO(f.read(n)), dtype=str, low_memory=False, encoding="latin-1")
                (crash if n.endswith("Crash.csv") else units if n.endswith("Units.csv") else cas if n.endswith("Casualty.csv") else []).append(t)
    return pd.concat(crash), pd.concat(units), pd.concat(cas)


def people(raw) -> pd.DataFrame:
    c, u, k = tables(raw)
    c = c.drop_duplicates("REPORT_ID")
    k = k.merge(u[["REPORT_ID", "Unit No", "Unit Type"]].drop_duplicates(["REPORT_ID", "Unit No"]),
                left_on=["REPORT_ID", "UND_UNIT_NUMBER"], right_on=["REPORT_ID", "Unit No"], how="left")
    k = k.merge(c[["REPORT_ID", "Year", "ACCLOC_X", "ACCLOC_Y"]], on="REPORT_ID", how="left")
    hurt = k["Injury Extent"].fillna("").str.strip()
    k["fatal"], k["serious"] = (hurt == "Fatal").astype(int), (hurt == "Admitted to Hospital").astype(int)
    k["slight"] = hurt.isin(["Treated at Hospital", "By Private", "Treated By Private Doctor", "Treated by Private Doctor"]).astype(int)
    unit = k["Unit Type"].fillna("").str.lower()
    k["road_user"] = "Car occupant"
    k.loc[unit.str.contains("omnibus|bus"), "road_user"] = "Bus passenger"
    k.loc[unit.str.contains("motor cycle|motor scooter|motorcycle"), "road_user"] = "Motorcyclist"
    k.loc[unit.str.contains("pedal cycle"), "road_user"] = "Cyclist"
    k.loc[unit.str.contains("scooter|wheeled toy|wheelchair|power assist") & ~unit.str.contains("motor scooter"), "road_user"] = "Other"
    k.loc[k["Casualty Type"].fillna("").str.strip().eq("Pedestrian") | unit.str.contains("pedestrian"), "road_user"] = "Pedestrian"
    k["year"] = pd.to_numeric(k["Year"], errors="coerce")
    k["x"], k["y"] = pd.to_numeric(k["ACCLOC_X"], errors="coerce"), pd.to_numeric(k["ACCLOC_Y"], errors="coerce")
    return k[(k[["fatal", "serious", "slight"]].sum(axis=1) > 0) & k.year.notna()]


def areas(raw):
    zf = raw / "sa2.geojson"
    if not zf.exists():
        layer("SA2", {"where": f"GCCSA_CODE_2021 = '{GCCSA}'"}).to_file(zf, driver="GeoJSON")
    import geopandas as gpd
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
    k = people(raw)
    years = [y for y in range(START, int(k.year.max()) + 1) if (k.year == y).any()]
    k = k[k.year.isin(years)]
    p, outside = points_in_areas(k.dropna(subset=["x", "y"]), "x", "y", CRS, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    wd = absau.workday_sa2_2016(res)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"ABS estimated resident population, June {pop_year}"},
                       {"key": "w", "label": "Workday population", "per": 10_000, "year": 2016, "when": f"2016 Census place of work, on 2021 areas, with June {pop_year} residents"}],
        "traffic": [],
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {},
                    "areas": {c: {"pop": [int(res.get(c, 0)), int(wd.get(c, 0))], "c": counts[c]} for c in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", tolerance=10)
    people_n = int(res.sum())
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, people_n, pop_year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), people_n, pop_year), pretty=True)
    print(f"Adelaide: {len(p):,} people killed or injured {years[0]} to {years[-1]} in {len(codes)} SA2s ({outside:,} outside); killed by year "
          f"{p.groupby('year').fatal.sum().astype(int).to_dict()}; users {p.groupby('road_user').fatal.sum().astype(int).to_dict()}; residents {people_n:,}")
    report(web)


def meta(years, n, pop, pop_year) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Adelaide", "country": "Australia", "country_code": "AU", "nation": "South Australia",
        "centre": [-34.9285, 138.6007], "counts": "people",
        "boundary": {"description": "Greater Adelaide (the ABS's greater capital city statistical area)",
                     "source": "Australian Bureau of Statistics, ASGS 2021", "url": "https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3"},
        "population": {"value": pop, "year": pop_year, "source": f"Australian Bureau of Statistics, estimated resident population at 30 June {pop_year}, summed over the {n} SA2s in Greater Adelaide",
                       "url": "https://www.abs.gov.au/statistics/people/population/regional-population", "when": f"30 June {pop_year}"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed: died within 30 days of the crash", "fatal_days": 30,
            "serious": "Admitted to hospital", "slight": "Treated at hospital or by a doctor, not admitted",
            "reported": "Crashes on South Australian roads reported to the police, compiled by the Department for Infrastructure and Transport",
        },
        "severity_map": {"fatal": "Injury Extent: Fatal", "serious": "Admitted to Hospital", "slight": "Treated at Hospital; By Private (doctor)"},
        "user_map": {"Pedestrian": "Casualty Type Pedestrian", "Cyclist": "unit type Pedal Cycle", "Motorcyclist": "Motor Cycle, Motor Scooter",
                     "Bus passenger": "Omnibus and other buses", "Car occupant": "cars, utes, vans and lorries",
                     "Other": "e-scooters, wheelchairs and other small vehicles"},
        "comparable": {"ksi": "hospital admission"},
        "levels": [{"key": "sa2", "label": "Neighbourhoods", "count": n, "boundary": "the ABS's 2021 statistical area 2 (SA2) units in Greater Adelaide"}],
        "match": "Each person placed at their crash's coordinates, in the SA2 they fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Department for Infrastructure and Transport (South Australia), Road Crash Data", "url": PAGE, "licence": "Creative Commons Attribution 4.0"},
            {"name": "Australian Bureau of Statistics, ASGS 2021 boundaries and estimated resident population by SA2", "url": "https://www.abs.gov.au/", "licence": "Creative Commons Attribution 4.0"},
            *absau.WORKDAY_SOURCES_2016,
        ],
        "attribution": "Government of South Australia, Department for Infrastructure and Transport (CC BY 4.0); Australian Bureau of Statistics (CC BY 4.0).",
        "caveats": [
            "Greater Adelaide is the ABS's capital city area, which takes in the Adelaide Hills and the edge of the Barossa as well as the metropolitan councils.",
            "Only crashes reported to the police are counted; many injury crashes, especially cyclists falling alone, aren't reported.",
            absau.WORKDAY_CAVEAT_2016,
            "There are no metro-wide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    build()
