"""Hong Kong from the Transport Department's road traffic accident statistics, by District Council district.

The Transport Department's yearly reports, compiled from the Police's accident records, give injury accidents by
District Council district and severity (Figure 2.6) and casualties by class of road user and degree of injury
(Figure 1.6), each as an Excel file. Districts' land population is the Census and Statistics Department's mid-year
estimate (table 110-02001), and the district boundaries are the Home Affairs Department's.

    .venv/bin/python -m pipeline.cities.hongkong
"""
from __future__ import annotations

import json

import geopandas as gpd
import pandas as pd

from ..common.export import report, write_areas, write_json
from ..common.fetch import fetch
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG = "hongkong"
TD = "https://www.td.gov.hk/filemanager/en/content_{}/{}.xls"
TD_PAGE = "https://www.td.gov.hk/en/road_safety/road_traffic_accident_statistics/2025/index.html"
CONTENT = {2018: 4951, 2019: 4994, 2020: 4995, 2021: 5056, 2022: 5138, 2023: 5197, 2024: 5240, 2025: 5282}  # each year's report
POP_API = "https://www.censtatd.gov.hk/api/get.php?id=110-02001&lang=en&full_series=1"
POP_PAGE = "https://www.censtatd.gov.hk/en/web_table.html?id=110-02001"
BOUNDARY = "https://www.had.gov.hk/psi/hong-kong-administrative-boundaries/hksar_18_district_boundary.json"
BOUNDARY_PAGE = "https://data.gov.hk/en-data/dataset/hk-had-json1-hong-kong-administrative-boundaries"
DISTRICTS = ["Central and Western", "Wan Chai", "Eastern", "Southern", "Yau Tsim Mong", "Sham Shui Po", "Kowloon City",
             "Wong Tai Sin", "Kwun Tong", "Kwai Tsing", "Tsuen Wan", "Tuen Mun", "Yuen Long", "North", "Tai Po", "Sha Tin",
             "Sai Kung", "Islands"]
MAP_USERS = ["Other"]  # the district tables don't split road users


def num(v) -> int:
    s = str(v).replace(" ", "").replace(",", "").replace("\xa0", "")
    return 0 if s in ("-", "", "nan") else int(float(s))


def td(raw, year: int, fig: str):
    """One figure's Excel file from a year's report (2018 and 2019 name them f2.6 rather than f2_6)."""
    dest = raw / f"{year}_{fig}.xls"
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    for name in (fig, fig.replace("_", ".", 1)):
        try:
            return fetch(TD.format(CONTENT[year], name), dest)
        except Exception:  # noqa: BLE001 (try the other naming)
            continue
    raise RuntimeError(f"no {fig} for {year}")


def rows(path) -> list[list]:
    x = pd.read_excel(path, header=None)
    return [[v for v in r if not (isinstance(v, float) and pd.isna(v))] for r in x.values.tolist()]


def accidents(path) -> dict[str, list[int]]:
    """Fatal, serious and slight injury accidents by District Council district (Figure 2.6)."""
    out = {}
    for r in rows(path):
        if len(r) >= 4 and isinstance(r[0], str) and r[0].strip() in DISTRICTS:
            out[r[0].strip()] = [num(v) for v in r[1:4]]
    if sorted(out) != sorted(DISTRICTS):
        raise RuntimeError(f"{path.name}: districts {sorted(set(DISTRICTS) - set(out))} missing")
    return out


def casualties(path) -> dict[str, list[int]]:
    """Killed, seriously and slightly injured by class of road user (Figure 1.6): pedestrians, passengers, drivers,
    and the motorcyclists and cyclists among the drivers."""
    out = {}
    for r in rows(path):
        if len(r) >= 4 and isinstance(r[0], str):
            key = r[0].strip().lower().replace(" ", "")
            if key in ("pedestrian", "passenger", "driver", "motorcyclist", "cyclist", "total"):
                out[key] = [num(v) for v in r[1:4]]
    if len(out) != 6:
        raise RuntimeError(f"{path.name}: found only {sorted(out)}")
    return out


def build() -> None:
    raw, _, web = dirs(SLUG)
    years = sorted(CONTENT)
    acc = {y: accidents(td(raw, y, "f2_6")) for y in years}
    cas = {y: casualties(td(raw, y, "f1_6")) for y in years}
    rows_ = []
    for y in years:
        c = cas[y]
        users = {"Pedestrian": c["pedestrian"], "Cyclist": c["cyclist"], "Motorcyclist": c["motorcyclist"],
                 "Car occupant": [c["passenger"][i] + c["driver"][i] - c["motorcyclist"][i] - c["cyclist"][i] for i in range(3)]}
        if [sum(v[i] for v in users.values()) for i in range(3)] != c["total"]:
            raise RuntimeError(f"{y}: road users don't add up to the total")
        for u in USERS:
            f, s, sl = users.get(u, [0, 0, 0])
            rows_.append({"year": y, "road_user": u, "fatal": f, "serious": s, "slight": sl})
    tot = pd.DataFrame(rows_)

    pop = json.loads(fetch(POP_API, raw / "pop_110-02001.json").read_text())["dataSet"]
    last = max(int(r["period"]) for r in pop if r["sv"] == "MYPOPN_LAND")
    land = {r["DCDesc"]: round(r["figure"] * 1000) for r in pop if r["sv"] == "MYPOPN_LAND" and int(r["period"]) == last}
    total = land["Total"]

    g = gpd.read_file(fetch(BOUNDARY, raw / "district_boundary.json"))
    g["name"] = g["District"].str.replace(r"\s+District$", "", regex=True).str.strip()
    g["id"] = g["地區號碼"].astype(str)
    if sorted(g["name"]) != sorted(DISTRICTS):
        raise RuntimeError(f"boundary names differ: {sorted(set(g['name']) ^ set(DISTRICTS))}")
    g = g.dissolve(by=["id", "name"], as_index=False)[["id", "name", "geometry"]].set_crs(4326, allow_override=True)
    areas = {}
    for _, r in g.iterrows():
        counts = []
        for y in years:
            counts += acc[y][r["name"]]
        areas[r["id"]] = {"pop": [land[r["name"]]], "c": counts}
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": MAP_USERS, "severities": SEVERITIES, "values": None,
        "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": last,
                        "when": f"mid-{last} land population (Census and Statistics Department)"}],
        "traffic": [], "levels": [{"key": "district", "label": "Districts", "file": "areas.geojson", "roads": {}, "areas": areas}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g.to_crs(2326), web / "areas.geojson", "id", "name", tolerance=20)  # HK 1980 Grid, in metres
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, last, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, total, last, sum(sum(v[0] for v in acc[y].values()) for y in years)), pretty=True)
    dead = {y: cas[y]["total"][0] for y in years}
    print(f"Hong Kong: {len(areas)} districts; killed by year {dead}; fatal accidents {years[0]}-{years[-1]} "
          f"{sum(sum(v[0] for v in acc[y].values()) for y in years)}; land population {total:,} (mid-{last})")
    report(web)


def meta(years, pop, last, fatal_acc) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Hong Kong", "country": "Hong Kong", "country_code": "HK",
        "centre": [22.3700, 114.1300], "counts": "collisions",
        "boundary": {"description": "The Hong Kong Special Administrative Region, mapped by its 18 District Council districts",
                     "source": "Home Affairs Department, district boundaries", "url": BOUNDARY_PAGE},
        "population": {"value": pop, "year": last,
                       "source": f"Census and Statistics Department, table 110-02001: land-based mid-year population, {last}",
                       "url": POP_PAGE, "when": f"mid-{last}"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed: died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: detained in hospital for more than 12 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Road traffic accidents involving personal injury, recorded by the Police",
            "map": "The map counts accidents, each by its worst injury; the territory's totals count people",
        },
        "severity_map": {"fatal": "fatal accidents (map); killed (totals)", "serious": "serious accidents (map); seriously injured (totals)",
                         "slight": "slight accidents (map); slightly injured (totals)"},
        "user_map": {"Pedestrian": "pedestrians killed or injured",
                     "Cyclist": "people riding bicycles (the Transport Department's cyclist drivers)",
                     "Motorcyclist": "people riding motorcycles (their pillion passengers count as vehicle occupants)",
                     "Car occupant": "everyone else: drivers of cars, taxis, buses, goods vehicles and others, and all passengers, which the yearly tables don't separate by vehicle",
                     "Other": "none: the map's districts don't split road users, so the map shows every accident as one group"},
        "comparable": {"ksi": None},
        "levels": [{"key": "district", "label": "Districts", "count": 18, "boundary": "Hong Kong's 18 District Council districts (Home Affairs Department)"}],
        "match": "The Transport Department's own district for each accident",
        "sources": [
            {"name": f"Transport Department, Road Traffic Accident Statistics {years[0]} to {years[-1]} (Figures 1.6 and 2.6)", "url": TD_PAGE,
             "licence": "Data.gov.hk terms of use (free reuse with acknowledgement)"},
            {"name": "Census and Statistics Department, table 110-02001: land area, mid-year population and population density by District Council district",
             "url": POP_PAGE, "licence": "Data.gov.hk terms of use (free reuse with acknowledgement)"},
            {"name": "Home Affairs Department, District boundary (via DATA.GOV.HK)", "url": BOUNDARY_PAGE,
             "licence": "Data.gov.hk terms of use (free reuse with acknowledgement)"},
        ],
        "attribution": "Transport Department, Census and Statistics Department and Home Affairs Department, Hong Kong SAR Government (via DATA.GOV.HK).",
        "caveats": [
            "The map counts accidents by district, each by its worst injury, from the Transport Department's yearly tables; the territory's totals count people.",
            "The district tables don't split road users, so the map shows all accidents together. The totals' road users come from the yearly casualty table, which separates pedestrians, passengers and drivers, and the motorcyclists and cyclists among the drivers: everyone in or on other vehicles, passengers included, is counted under car occupants.",
            "Serious injuries are people detained in hospital for more than 12 hours, so killed-or-seriously-injured figures aren't compared with other cities.",
            f"District populations are the mid-{last} land-based estimates, used for every year; the territory's figure leaves out the small marine population.",
            "There are no territory-wide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
