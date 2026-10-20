"""Chicago from the City of Chicago's Traffic Crashes open data (people, crashes and vehicles) by census tract, 2018
onwards (the records cover the whole city from September 2017), with ACS residents and people who walk to work.

    .venv/bin/python -m pipeline.cities.chicago
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd

from ..common import hpms, lodes, us
from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch, socrata
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, STATE, PLACE, COUNTIES, CRS, START = "chicago", "17", "14000", ["031", "043"], 26971, 2018
PORTAL = "data.cityofchicago.org"
PEOPLE, CRASHES, VEHICLES = "u6pd-qa9d", "85ca-t3if", "68nd-jvt3"
AREAS = "https://data.cityofchicago.org/resource/igwz-8jzy.geojson"  # the 77 community areas
INJURED = "'FATAL','INCAPACITATING INJURY','NONINCAPACITATING INJURY','REPORTED, NOT EVIDENT'"
ACS = f"{us.ACS_YEAR - 4} to {us.ACS_YEAR} American Community Survey"
SINCE = f"crash_date >= '{START}-01-01T00:00:00'"
DISCLAIMER = ("This site provides applications using data that has been modified for use from its original source, "
              "www.cityofchicago.org, the official website of the City of Chicago. The City of Chicago makes no claims as to "
              "the content, accuracy, timeliness, or completeness of any of the data provided at this site. The data provided "
              "at this site is subject to change at any time. It is understood that the data provided at this site is being "
              "used at one's own risk.")


def download(raw) -> None:
    socrata(PORTAL, PEOPLE, raw / "people.csv", where=f"injury_classification in ({INJURED}) AND {SINCE}",
            select="person_id,person_type,crash_record_id,vehicle_id,crash_date,injury_classification")
    socrata(PORTAL, CRASHES, raw / "crashes.csv", where=f"injuries_total > 0 AND {SINCE}",
            select="crash_record_id,crash_date,latitude,longitude")
    kinds = " OR ".join(f"vehicle_type like '%{k}%'" for k in ("CYCLE", "MOPED", "BUS", "TRUCK", "TRACTOR", "TRAILER"))
    socrata(PORTAL, VEHICLES, raw / "vehicles.csv", where=f"{SINCE} AND ({kinds})", select="vehicle_id,vehicle_type")
    fetch(AREAS, raw / "community_areas.geojson")


def occupant(vt: pd.Series) -> pd.Series:
    """Drivers and passengers by their vehicle: buses, motorcycles and mopeds, goods vehicles, otherwise cars."""
    v = vt.fillna("").str.upper()
    return pd.Series(np.select([v.str.contains("BUS"), v.str.contains("MOTORCYCLE|MOPED|MOTOR DRIVEN CYCLE|AUTOCYCLE"),
                                v.str.contains("TRUCK|TRACTOR|TRAILER")], ["Bus passenger", "Motorcyclist", "Other"],
                               "Car occupant"), index=vt.index)


def main() -> None:
    raw, _, web = dirs(SLUG)
    download(raw)
    tracts, city = us.city_tracts(STATE, PLACE, CRS)
    areas = gpd.read_file(raw / "community_areas.geojson").to_crs(CRS)
    name_col = next(c for c in areas.columns if c.lower() == "community")
    pts = gpd.GeoDataFrame(tracts[["id"]], geometry=tracts.representative_point(), crs=CRS)
    parent = gpd.sjoin(pts, areas[[name_col, "geometry"]], how="left", predicate="within").drop_duplicates("id")
    tracts["p"] = tracts["id"].map(parent.set_index("id")[name_col].str.title())
    tracts["name"] = tracts["NAMELSAD"].str.replace("Census Tract", "Tract", regex=False)

    p = pd.read_csv(raw / "people.csv", low_memory=False)
    p["year"] = pd.to_datetime(p["crash_date"]).dt.year
    last = int(p["year"].max()) - 1  # the latest year is still in progress
    p = p[p["year"].between(START, last)].copy()
    ic = p["injury_classification"]
    p["fatal"], p["serious"] = (ic == "FATAL").astype(float), (ic == "INCAPACITATING INJURY").astype(float)
    p["slight"] = ic.isin(["NONINCAPACITATING INJURY", "REPORTED, NOT EVIDENT"]).astype(float)
    veh = pd.read_csv(raw / "vehicles.csv").drop_duplicates("vehicle_id").set_index("vehicle_id")["vehicle_type"]
    pt = p["person_type"].fillna("")
    occ = occupant(p["vehicle_id"].map(veh))
    p["road_user"] = np.select([pt == "PEDESTRIAN", pt == "BICYCLE", pt.isin(["DRIVER", "PASSENGER"])],
                               ["Pedestrian", "Cyclist", occ], "Other")
    c = pd.read_csv(raw / "crashes.csv")
    c = c[(c["latitude"].abs() > 1) & (c["longitude"].abs() > 1)]
    p = p.merge(c[["crash_record_id", "latitude", "longitude"]], on="crash_record_id", how="inner")
    n_located = len(p)
    p, outside = points_in_areas(p, "longitude", "latitude", 4326, tracts, ["id"], 100)
    years = list(range(START, last + 1))
    print(f"Chicago: {n_located:,} injured people with a location, {len(p):,} in the city's tracts, {outside:,} outside; "
          f"{years[0]} to {years[-1]}; users {p['road_user'].value_counts().to_dict()}; "
          f"fatal {int(p['fatal'].sum())}, serious {int(p['serious'].sum())}, slight {int(p['slight'].sum())}")

    acs = us.acs_tracts(STATE, COUNTIES)
    jobs, lyear = lodes.tract_jobs(STATE)
    wd = lodes.workday(acs["resident"], jobs)
    codes = list(tracts["id"])
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    tr, links, used = hpms.traffic(tracts[["id", "geometry"]], "IL", years, SLUG, CRS)
    on = hpms.on_counted(p, "longitude", "latitude", links, CRS)
    counted = flat_counts(p[on.values], "id", codes, years, USERS, SEVERITIES)
    print(f"chicago: HPMS years {sorted(set(used.values()))}; {int(on.sum()):,} of {len(p):,} on counted roads")
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": us.ACS_YEAR, "when": ACS},
                       {"key": "walk", "label": "Walking to work", "per": 1_000, "year": us.ACS_YEAR, "when": ACS, "user": "Pedestrian"},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": lyear, "when": f"LODES {lyear} jobs with {ACS} residents"}],
        "traffic": [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100}],
        "counted_roads": hpms.COUNTED,
        "levels": [{"key": "tracts", "label": "Census tracts", "file": "areas.geojson", "roads": {"t": "counted"},
                    "areas": {k: {"pop": [int(acs["resident"].get(k, 0)), int(acs["walk"].get(k, 0)), int(wd.get(k, 0))], "c": counts[k],
                                  "m": counted[k], "t": [round(float(tr.at[k, y]), 2) for y in years]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(tracts, web / "areas.geojson", "id", "name", "p", tolerance=10)
    pop = us.census_2020(STATE, PLACE)
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, pop, 2020, ksi=True), pretty=True)
    m = meta(years, len(codes), pop)
    m["sources"] += [lodes.SOURCE, hpms.SOURCE]
    m["caveats"].insert(-1, lodes.caveat(lyear))
    m["caveats"][-1] = hpms.caveat(used)
    write_json(web / "meta.json", m, pretty=True)
    print(f"Chicago workday population {int(wd.reindex(codes).sum()):,} against {int(acs['resident'].reindex(codes).sum()):,} residents (LODES {lyear})")
    report(web)


def meta(years: list[int], n: int, pop: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Chicago", "country": "United States", "country_code": "US",
        "nation": "Illinois", "centre": [41.8781, -87.6298],
        "boundary": {"description": "The City of Chicago, within its city limits", "source": "U.S. Census Bureau, 2023 cartographic boundary files (places)",
                     "url": f"{us.GENZ}/cb_2023_{STATE}_place_500k.zip"},
        "population": {"value": pop, "year": 2020, "source": "U.S. Census Bureau, 2020 Census (P.L. 94-171), City of Chicago",
                       "url": "https://data.census.gov/"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days: the City updates fatalities in these records for up to 30 days after the crash", "fatal_days": 30,
            "serious": "Incapacitating injury, as the responding officer recorded it (KABCO A)",
            "slight": "Non-incapacitating injury, or an injury reported but not evident (KABCO B and C)",
            "reported": "Crashes reported to the Chicago Police Department",
        },
        "severity_map": {"fatal": "FATAL", "serious": "INCAPACITATING INJURY", "slight": "NONINCAPACITATING INJURY, REPORTED, NOT EVIDENT"},
        "user_map": {"Pedestrian": "PEDESTRIAN", "Cyclist": "BICYCLE", "Motorcyclist": "drivers and passengers of motorcycles and mopeds",
                     "Car occupant": "drivers and passengers of every other vehicle", "Bus passenger": "drivers and passengers of buses",
                     "Other": "goods vehicle occupants, other non-motor vehicles and everyone else"},
        "comparable": {"ksi": None},
        "levels": [{"key": "tracts", "label": "Census tracts", "count": n, "boundary": "2020 census tracts inside the city limits"}],
        "match": "Injured people placed in the census tract where their crash happened (within 100 m of an edge)",
        "sources": [
            {"name": "City of Chicago, Traffic Crashes: People, Crashes and Vehicles", "url": "https://data.cityofchicago.org/d/u6pd-qa9d",
             "licence": "City of Chicago Data Portal terms of use"},
            {"name": "City of Chicago, Boundaries: Community Areas", "url": "https://data.cityofchicago.org/d/igwz-8jzy",
             "licence": "City of Chicago Data Portal terms of use"},
            {"name": f"U.S. Census Bureau: 2020 Census, ACS {us.ACS_YEAR - 4} to {us.ACS_YEAR} 5-year estimates (B01003, B08301) and cartographic boundary files",
             "url": "https://www.census.gov/data/developers.html", "licence": "Public domain (U.S. government work)"},
        ],
        "attribution": f"City of Chicago and U.S. Census Bureau. {DISCLAIMER}",
        "caveats": [
            "Chicago's records cover the whole city only from September 2017, so the map starts in 2018.",
            "Injuries are as the responding officer recorded them; deaths are updated for up to 30 days after the crash.",
            f"Residents and walking to work are {us.ACS_YEAR - 4} to {us.ACS_YEAR} American Community Survey estimates, with margins of error.",
            "There are no citywide traffic counts on the same basis, so Chicago's map has population measures only.",
        ],
    }


if __name__ == "__main__":
    main()
