"""Taipei from the city police's records of accidents with deaths or injuries (A1 and A2), one row per party, by the
city's 456 villages (里), with household-registration residents.

Each party's injury degree (受傷程度) says whether they died within 24 hours (1), died within 2 to 30 days (5),
were injured (2) or were unhurt (3); 4 is unknown. So deaths count within 30 days. The records don't separate serious
from slight injuries, so every injury counts as slight. Passengers (車種 H02) are recorded without their vehicle,
so they fall under Other. Village boundaries come from the taiwan-atlas package (National Land Surveying and Mapping
Center data), because TGOS blocks scripted downloads.

    .venv/bin/python -m pipeline.cities.taipei
"""
from __future__ import annotations

import io

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, CRS = "taipei", 3826  # TWD97 / TM2 zone 121
BASE = "https://data.taipei/api/dataset/2f238b4f-1b27-4085-93e9-d684ef0e2735/resource/{r}/download"
FILES = {2015: "0c6e230f-32b7-4ef4-a03c-e66ce35bfb86", 2016: "660d29dd-1399-4898-abc5-3e624708d5e4", 2017: "fd15b53c-b417-4217-9409-f93db1d7fed2",
         2018: "cd47ccc6-9ebc-4120-8a86-4622f653b29a", 2019: "f47c1289-9e2f-49aa-a328-37708402a9ac", 2020: "98b5e133-4478-4541-9e12-e8f721f0b03b",
         2021: "ebdbe6de-71da-4a42-aed4-21b818e79f70", 2022: "2b92f718-bc87-4260-9b38-68d48bf01658", 2023: "abf81068-1bb7-414f-868e-29dffd7561bf",
         2024: "1a08afea-6b2e-4c07-a7a2-17dfba7541f5", 2025: "83d6d29c-6801-41a2-95c6-47d551646db3"}
DATASET = "https://data.gov.tw/dataset/130110"
POP = "https://data.taipei/api/dataset/a6394e3f-3514-4542-87bd-de4310a40db3/resource/c8f5b53d-ef3d-4321-ae8e-58cd2a5ee73c/download"
VILLAGES = "https://unpkg.com/taiwan-atlas/villages-10t.json"


def fetch(url: str, path):
    if not path.exists():
        r = requests.get(url, headers=UA, timeout=600)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def read(path) -> pd.DataFrame:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp950", "big5"):
        try:
            return pd.read_csv(io.StringIO(raw.decode(enc)), dtype=str)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"can't decode {path}")


def col(d: pd.DataFrame, *keys: str) -> str | None:
    return next((c for c in d.columns if any(k in c for k in keys)), None)


def road_user(v: pd.Series) -> pd.Series:
    v = v.fillna("").str.strip().str.upper()
    out = pd.Series("Other", index=v.index)
    out[v.str.match(r"^B")] = "Car occupant"          # cars, taxis and light goods vehicles
    out[v.str.match(r"^A0")] = "Bus passenger"        # buses and coaches
    out[v.str.match(r"^C")] = "Motorcyclist"          # motorcycles and mopeds
    out[v.isin(["F01", "F02"])] = "Cyclist"           # bicycles and pedal-assisted bicycles
    out[v == "H01"] = "Pedestrian"
    return out


def people(raw) -> pd.DataFrame:
    frames = []
    for y, rid in FILES.items():
        path = fetch(BASE.format(r=rid), raw / f"accidents_{y}.csv")
        d = read(path)
        if col(d, "座標-X") is None:  # the files before the coordinates were added can't be mapped
            print(f"  {y}: no coordinates, skipped")
            path.unlink()
            continue
        party = col(d, "當事人序號")
        if party is not None and set(d[party].str.strip().unique()) <= {"1"}:
            # 2025's file lists only each accident's first party (one row per accident), so it can't count people
            print(f"  {y}: first parties only, skipped")
            continue
        hurt = d[col(d, "受傷程度")].str.strip()
        d = d[hurt.isin(["1", "2", "5"])]
        hurt = d[col(d, "受傷程度")].str.strip()
        frames.append(pd.DataFrame({
            "year": y, "lon": pd.to_numeric(d[col(d, "座標-X")], errors="coerce"), "lat": pd.to_numeric(d[col(d, "座標-Y")], errors="coerce"),
            "fatal": hurt.isin(["1", "5"]).astype(int), "serious": 0, "slight": (hurt == "2").astype(int),
            "within24": (hurt == "1").astype(int), "road_user": road_user(d[col(d, "車種")])}))
    p = pd.concat(frames, ignore_index=True)
    ok = p.lon.between(121.3, 121.8) & p.lat.between(24.9, 25.3)
    p.loc[~ok, ["lon", "lat"]] = None
    return p


def areas(raw) -> gpd.GeoDataFrame:
    z = gpd.read_file(fetch(VILLAGES, raw / "villages-10t.json"), layer="villages")
    z = z[z["VILLCODE"].astype(str).str.startswith("63000")].copy()
    z = z.set_crs(4326, allow_override=True).to_crs(CRS)
    z["id"], z["name"], z["parent"] = z["VILLCODE"].astype(str), z["VILLNAME"], z["TOWNNAME"]
    return z


def residents(raw) -> tuple[pd.Series, str]:
    d = read(fetch(POP, raw / "village_pop.csv"))
    d["ym"] = d["年份"].astype(int) * 100 + d["月份"].astype(int)
    d = d[(d.ym == d.ym.max()) & (d["性別"].str.strip() == "計") & (d["區域代碼"].str.len() == 11)]
    ym = int(d.ym.iloc[0])
    return pd.Series(pd.to_numeric(d["總計"]).values, index=d["區域代碼"].values), f"{ym // 100 + 1911}-{ym % 100:02d}"


def build() -> None:
    raw, _, web = dirs(SLUG)
    z = areas(raw)
    codes = list(z["id"])
    res, when = residents(raw)
    p = people(raw)
    years = sorted(p.year.unique().tolist())
    placed, outside = points_in_areas(p.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(placed, "id", codes, years, USERS, SEVERITIES)
    pop_year = int(when[:4])
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"household registration, {when}"}],
        "traffic": [],
        "levels": [{"key": "li", "label": "Villages", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", parent_col="parent", tolerance=5)
    total = int(res.reindex(codes).fillna(0).sum())
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, total, pop_year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), total, pop_year, when), pretty=True)
    print(f"Taipei: {len(p):,} people killed or injured {years[0]} to {years[-1]}; {len(placed):,} placed in {len(codes)} villages ({outside:,} outside, "
          f"{int(p.lon.isna().sum()):,} without usable coordinates); deaths within 30 days {int(p.fatal.sum())} (within 24 hours {int(p.within24.sum())}); "
          f"deaths a year {p.groupby('year').fatal.sum().astype(int).to_dict()}; by user {p.groupby('road_user').fatal.sum().astype(int).to_dict()}; "
          f"residents {total:,} ({when}); population codes without a polygon {len(set(res.index) - set(codes))}")
    report(web)


def meta(years: list[int], n: int, pop: int, pop_year: int, when: str) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Taipei", "country": "Taiwan", "country_code": "TW", "nation": None,
        "centre": [25.0375, 121.5637],
        "boundary": {"description": "Taipei City, mapped by its 456 villages (里)",
                     "source": "National Land Surveying and Mapping Center village boundaries, via the taiwan-atlas package", "url": VILLAGES},
        "population": {"value": pop, "year": pop_year, "source": f"Taipei City Government, household registration by village, {when}",
                       "url": "https://data.gov.tw/dataset/136896", "when": when},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident (within 24 hours, or 2 to 30 days later)", "fatal_days": 30,
            "serious": "Not recorded: the police records don't separate serious from slight injuries", "slight": "Injured",
            "reported": "A1 and A2 accidents (with deaths or injuries) recorded by the Taipei City Police",
        },
        "severity_map": {"fatal": "受傷程度 1 or 5", "serious": "none", "slight": "受傷程度 2"},
        "user_map": {"Pedestrian": "車種 H01", "Cyclist": "車種 F01, F02 (bicycles, pedal-assisted bicycles)", "Motorcyclist": "車種 C (motorcycles, mopeds)",
                     "Car occupant": "車種 B (cars, taxis, light goods vehicles)", "Bus passenger": "車種 A0 (buses)",
                     "Other": "lorries, special and military vehicles, e-bikes and other light vehicles, and passengers (H02), whose vehicle isn't recorded"},
        "comparable": {"ksi": None},
        "levels": [{"key": "li", "label": "Villages", "count": n, "boundary": "Taipei's 456 villages (里)"}],
        "match": "People placed in the village their accident's coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Taipei City Police Department, A1 and A2 traffic accident data (臺北市死傷交通事故資料)", "url": DATASET,
             "licence": "Open Government Data License, version 1.0"},
            {"name": "Taipei City Government, population by village (臺北市各里人口數按年齡分)", "url": "https://data.gov.tw/dataset/136896",
             "licence": "Open Government Data License, version 1.0"},
            {"name": "taiwan-atlas (village boundaries from the National Land Surveying and Mapping Center)", "url": "https://github.com/dkaoster/taiwan-atlas",
             "licence": "MIT; boundaries under the Open Government Data License"},
        ],
        "attribution": "Taipei City Government and the National Land Surveying and Mapping Center, under the Open Government Data License.",
        "caveats": [
            "Taipei's records don't separate serious from slight injuries, so its map's serious category is empty and every injury counts as slight.",
            "Passengers are recorded without their vehicle, so they count under Other, whatever they were riding in.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
            "The 2025 file lists only the first party in each accident, not everyone involved, so it can't count the people hurt; the series ends in 2024.",
        ],
    }


if __name__ == "__main__":
    build()
