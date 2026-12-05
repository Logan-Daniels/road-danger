"""Tokyo (the 23 special wards) from the National Police Agency's open traffic accident data (honhyo: one row per
injury accident, with its deaths within 24 hours, its injured and the type and injury of its first two parties), by
ward, with the Tokyo Metropolitan Government's population estimates and daytime population.

Casualties are given to road users from the first two parties: a party who died or was hurt counts as their own type
of road user, and any further deaths or injuries (passengers, mostly) go to the vehicle the first party was using.
Japan's open data don't separate serious from slight injuries, so every injury counts as slight here.

    .venv/bin/python -m pipeline.cities.tokyo
"""
from __future__ import annotations

import io

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common import estat
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SEVS = ["fatal", "slight"]  # the open data don't separate serious injuries, so the map offers killed and injured only

SLUG, START, LAST = "tokyo", 2019, 2025
NPA = "https://www.npa.go.jp/publications/statistics/koutsuu/opendata/{y}/honhyo_{y}.csv"
NPA_PAGE = "https://www.npa.go.jp/publications/statistics/koutsuu/opendata/index_opendata.html"
WARDS = "https://raw.githubusercontent.com/dataofjapan/land/master/tokyo.geojson"
POP = "https://www.toukei.metro.tokyo.lg.jp/jsuikei/2026/js269v0000_1.csv"  # population estimate, 1 September 2026
DAYTIME = "https://www.toukei.metro.tokyo.lg.jp/tyosoku/ty20rv0100.csv"  # daytime population by municipality
BROWSER = {"User-Agent": "Mozilla/5.0"}


def kind(code: pd.Series) -> pd.Series:
    """The NPA's party types (当事者種別) as the project's road users."""
    c = pd.to_numeric(code, errors="coerce").fillna(0).astype(int)
    return pd.Series(np.select([c == 61, c.isin([51, 52]), c.between(31, 36), c == 1, c.isin([2, 3, 4, 5, 7])],
                               ["Pedestrian", "Cyclist", "Motorcyclist", "Bus passenger", "Car occupant"], "Other"), index=code.index)


def accidents(raw) -> pd.DataFrame:
    f = raw / "honhyo_tokyo_wards.csv"
    if not f.exists():
        frames = []
        for y in range(START, LAST + 1):
            r = requests.get(NPA.format(y=y), headers=BROWSER, timeout=900)
            r.raise_for_status()
            d = pd.read_csv(io.BytesIO(r.content), encoding="cp932", dtype=str)
            d.columns = [c.replace("\u3000", " ").strip() for c in d.columns]
            frames.append(d[(d["都道府県コード"].str.strip() == "30") & d["市区町村コード"].str.strip().astype(int).between(101, 123)])
        pd.concat(frames).to_csv(f, index=False)
    d = pd.read_csv(f, dtype=str)
    col = lambda key: next(c for c in d.columns if c.replace(" ", "").startswith(key))
    num = lambda c: pd.to_numeric(d[c], errors="coerce").fillna(0).astype(int)
    year, ward = num(col("発生日時年")), "13" + d[col("市区町村コード")].str.strip().str.zfill(3)
    deaths, injured = num(col("死者数")), num(col("負傷者数"))
    ua, ub = kind(d[col("当事者種別（当事者A）")]), kind(d[col("当事者種別（当事者B）")])
    la, lb = num(col("人身損傷程度（当事者A）")), num(col("人身損傷程度（当事者B）"))
    rows = []
    for sev, level, total in (("fatal", 1, deaths), ("slight", 2, injured)):
        a_hit, b_hit = (la == level).astype(int), (lb == level).astype(int)
        rest = (total - a_hit - b_hit).clip(lower=0)  # passengers and others beyond the first two parties
        for who, n in ((ua, a_hit), (ub, b_hit), (ua, rest)):
            part = pd.DataFrame({"year": year, "id": ward, "road_user": who, sev: n})
            rows.append(part[part[sev] > 0])
    p = pd.concat(rows, ignore_index=True).fillna(0)
    for s in SEVERITIES:
        p[s] = p.get(s, 0)
    p[SEVERITIES] = p[SEVERITIES].fillna(0)
    return p[p.year.between(START, LAST)]


def table(url: str, path) -> pd.DataFrame:
    if not path.exists():
        r = requests.get(url, headers=BROWSER, timeout=300)
        r.raise_for_status()
        path.write_bytes(r.content)
    return pd.read_csv(path, encoding="utf-8-sig", dtype=str)


def build() -> None:
    raw, _, web = dirs(SLUG)
    gf = raw / "tokyo.geojson"
    if not gf.exists():
        r = requests.get(WARDS, headers=BROWSER, timeout=300)
        r.raise_for_status()
        gf.write_bytes(r.content)
    g = gpd.read_file(gf).set_crs(4326, allow_override=True)  # the file says EPSG:900913, but its coordinates are longitude and latitude
    g = g[pd.to_numeric(g["code"], errors="coerce").notna()].copy()
    g["id"] = (pd.to_numeric(g["code"]) // 10).astype(int).astype(str)
    g = g[g["id"].astype(int).between(13101, 13123)].copy()
    g["name"] = g["ward_en"].str.replace(" Ku", "", regex=False)
    g = g.to_crs(6677)  # JGD2011 / Japan Plane Rectangular CS IX, in metres, so the simplification tolerance is in metres
    pop = table(POP, raw / "pop_2026_09.csv")
    pop = pd.to_numeric(pop.set_index(pop.columns[1])[pop.columns[3]], errors="coerce").dropna().astype(int)
    day = table(DAYTIME, raw / "daytime_pop.csv")
    day = pd.to_numeric(day.set_index(day.columns[1])["2020年"], errors="coerce").dropna().astype(int)
    pop, day = pop[~pop.index.duplicated()], day[~day.index.duplicated()]  # the first block of each table is the total population
    codes = sorted(g["id"])
    res, wd = pop.reindex(codes).fillna(0), day.reindex(codes).fillna(0)
    p = accidents(raw)
    years = list(range(START, LAST + 1))
    counts = flat_counts(p, "id", codes, years, USERS, SEVS)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2026, "when": "TMG population estimate, 1 September 2026"},
                       {"key": "d", "label": "Daytime population", "per": 10_000, "year": 2020, "when": "TMG daytime population, 2020"}]
                      + ([estat.WORKDAY_ENTRY] if (w := estat.workday_areas(pd.Series([res.get(k, 0) for k in codes], index=codes))) is not None else []),
        "traffic": [],
        "levels": [{"key": "wards", "label": "Wards", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(wd.get(k, 0))] + ([int(w[k])] if w is not None else []), "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=20)
    total = int(pop.loc["13100"])
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, total, 2026, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), total, int(wd.sum())), pretty=True)
    print(f"Tokyo (23 wards): {int(p.fatal.sum())} deaths within 24 hours and {int(p.slight.sum()):,} injured, {years[0]} to {years[-1]}; "
          f"deaths by user {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; residents {total:,}; daytime {int(wd.sum()):,}")
    report(web)


def meta(years: list[int], n: int, pop: int, daytime: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Tokyo", "country": "Japan", "country_code": "JP", "nation": None,
        "centre": [35.6895, 139.6917],
        "boundary": {"description": "Tokyo's 23 special wards (the ku-bu, the former City of Tokyo), part of the Tokyo Metropolis",
                     "source": "dataofjapan/land (from the Geospatial Information Authority of Japan's boundaries)", "url": "https://github.com/dataofjapan/land"},
        "population": {"value": pop, "year": 2026, "source": "Tokyo Metropolitan Government, population estimate for the 23 wards, 1 September 2026",
                       "url": "https://www.toukei.metro.tokyo.lg.jp/jsuikei/js-index.htm", "when": "1 September 2026"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 24 hours of the accident", "fatal_days": 1,
            "serious": "Not available: Japan's open accident data don't separate serious from slight injuries",
            "slight": "Injured, needing treatment", "reported": "Injury accidents recorded by the police (Tokyo Metropolitan Police Department)",
        },
        "severity_map": {"fatal": "死者数 (deaths within 24 hours)", "serious": "none", "slight": "負傷者数 (injured)"},
        "user_map": {"Pedestrian": "当事者種別 61", "Cyclist": "51, 52 (bicycles, including power-assisted)", "Motorcyclist": "31 to 36 (motorcycles and mopeds)",
                     "Bus passenger": "01 (large passenger vehicles)", "Car occupant": "02 to 07 (other passenger cars)",
                     "Other": "goods vehicles, e-scooters, trams, trains and others"},
        "comparable": {"ksi": None},
        "levels": [{"key": "wards", "label": "Wards", "count": n, "boundary": "Tokyo's 23 special wards"}],
        "match": "Accidents counted in the ward the police recorded (市区町村コード)",
        "sources": [
            {"name": "National Police Agency, 交通事故統計情報のオープンデータ (main table, honhyo), 2019 to 2025", "url": NPA_PAGE,
             "licence": "Public Data License (Japan), compatible with CC BY 4.0"},
            {"name": "Tokyo Metropolitan Government, 東京都の人口（推計） and 東京都昼間人口の予測", "url": "https://www.toukei.metro.tokyo.lg.jp/",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "dataofjapan/land, Tokyo municipal boundaries", "url": "https://github.com/dataofjapan/land", "licence": "CC BY 4.0 (GSI data)"},
        ],
        "attribution": "National Police Agency and Tokyo Metropolitan Government, licensed under CC BY 4.0 or compatible terms.",
        "caveats": [
            "Deaths count only if they happen within 24 hours of the accident, so Tokyo's figures run below those of cities that count 30 days.",
            "Japan's open data don't separate serious from slight injuries, so every injury is counted as slight and Tokyo isn't compared on serious injuries.",
            "Each casualty goes to a road user from the accident's first two parties; further casualties, mostly passengers, go to the first party's vehicle.",
            f"Daytime population ({daytime:,} in the 23 wards) is the Tokyo Metropolitan Government's figure for 2020: residents, minus those who work or study elsewhere, plus those who come in.",
            "There are no citywide traffic counts on the same basis, so the map has residents and daytime population only.",
        ],
    }


if __name__ == "__main__":
    build()
