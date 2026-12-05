"""Milan from the City of Milan's open data (Comune di Milano, from the Polizia Locale's records): road accidents and
the people killed and injured in each of the nine Municipi, month by month from 2020, with the Municipi's residents
from the City's population register and their boundaries from OpenStreetMap. The tables count people, but don't
split serious injuries or say who was hurt, so the map has deaths and all injuries for everyone, like Vienna's.

    .venv/bin/python -m pipeline.cities.milan
"""
from __future__ import annotations

import io
import re
import zipfile

import geopandas as gpd
import pandas as pd

from ..common.export import report, write_areas, write_json
from ..common.fetch import fetch
from ..common.germany import _rings, overpass
from ..common.schema import SCHEMA_VERSION, dirs
from ..common.summary import summarize

SLUG, CRS, SEVS, USERS1 = "milan", 32632, ["fatal", "slight"], ["Other"]  # WGS 84 / UTM 32N
LAST_YEAR = 2024  # see main(): 2025's deaths look provisional
BASE = "https://dati.comune.milano.it/dataset"
BY_MUNICIPIO = f"{BASE}/9f7bcc9c-20a4-4e48-a7cd-99b15ed11102/resource/45b317ca-710a-4a9e-b81b-f380c24d8398/download/ds177_trafficotrasporti_incidenti_stradali_persone_infortunate_mese_zona_2001-2025.csv"
CITYWIDE = f"{BASE}/584ddc0f-419e-412e-a7ca-d90224418f06/resource/2664a1cd-fe74-436a-9114-6a265cc8eaef/download/ds175_trafficotrasporti_incidenti_stradali_persone_infortunate_mese_2001-2025.csv"
PAGE177 = "https://dati.comune.milano.it/dataset/ds177-trafficotrasporti-incidenti-stradali-persone-infortunate-mese-zo"
PAGE175 = "https://dati.comune.milano.it/dataset/ds175-trafficotrasporti-incidenti-stradali-persone-infortunate-mese"
POP_PAGE = "https://dati.comune.milano.it/dataset/ds29-popolazione-residenti-cittadinanza-municipio"


def population(raw) -> tuple[dict[str, int], int]:
    z = raw / "ds29.zip"
    if not z.exists():
        import requests
        from ..common.fetch import UA
        meta = requests.get("https://dati.comune.milano.it/api/3/action/package_show", params={"id": POP_PAGE.rsplit("/", 1)[-1]}, headers=UA, timeout=60).json()
        fetch(next(r["url"] for r in meta["result"]["resources"] if r["format"] == "CSV"), z)
    with zipfile.ZipFile(z) as f:
        d = pd.read_csv(io.BytesIO(f.read(f.namelist()[0])), sep=";", encoding="utf-8-sig", low_memory=False)
    year = int(d["Anno"].max())
    p = d[d["Anno"] == year].groupby("Municipio")["Residenti"].sum()
    return {str(int(k)): int(v) for k, v in p.items()}, year


def municipi(raw) -> gpd.GeoDataFrame:
    q = ('[out:json][timeout:180];area["name"="Milano"]["boundary"="administrative"]["admin_level"="8"]->.a;'
         'relation(area.a)["boundary"="administrative"]["admin_level"="10"]["name"~"^Municipio"];out geom;')
    rows = []
    for e in overpass(q, raw / "osm_municipi.json").get("elements", []):
        if e.get("type") != "relation":
            continue
        m = re.match(r"Municipio (\d)", e["tags"].get("name", ""))
        if not m:
            continue
        shell, hole = _rings(e.get("members", []), "outer"), _rings(e.get("members", []), "inner")
        rows.append({"id": m.group(1), "name": f"Municipio {m.group(1)}",
                     "geometry": shell.difference(hole) if hole is not None and not hole.is_empty else shell})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    return g.sort_values("id", key=lambda s: s.astype(int)).reset_index(drop=True)


def build() -> None:
    raw, _, web = dirs(SLUG)
    raw.mkdir(parents=True, exist_ok=True)
    zm = pd.read_csv(fetch(BY_MUNICIPIO, raw / "ds177.csv"), sep=";")
    cw = pd.read_csv(fetch(CITYWIDE, raw / "ds175.csv"), sep=";")
    # 2025 has all twelve months and the usual injuries but 21 deaths against 43 and 38 in the two years before, which
    # looks like a provisional count that doesn't yet include people who died later, so the series ends in 2024
    # until the Comune revises it (DECISIONS.md, 2026-12-05)
    years = sorted(int(y) for y in zm["Anno"].unique() if int(y) <= LAST_YEAR)
    zm["Municipio"] = zm["Municipio"].astype("string").str.replace(r"\.0$", "", regex=True)
    by = zm.groupby(["Anno", "Municipio"])[["Morti", "Feriti"]].sum()
    g = municipi(raw)
    pop, pop_year = population(raw)
    areas = {}
    for k in g["id"]:
        c = []
        for y in years:
            row = by.loc[(y, k)] if (y, k) in by.index else {"Morti": 0, "Feriti": 0}
            c += [int(row["Morti"]), int(row["Feriti"])]
        areas[k] = {"pop": [pop.get(k, 0)], "c": c}
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS1, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"{pop_year} (Comune di Milano)"}],
        "traffic": [], "levels": [{"key": "municipio", "label": "Municipi", "file": "areas.geojson", "roads": {}, "areas": areas}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    t = cw[cw["Anno"].isin(years)].groupby("Anno")[["Morti", "Feriti"]].sum()
    tot = pd.DataFrame({"year": t.index.astype(int), "road_user": "Other", "fatal": t["Morti"].values, "slight": t["Feriti"].values})
    total = sum(pop.values())
    unassigned = int(zm[zm["Municipio"].isna() | (zm["Municipio"] == "")][["Morti", "Feriti"]].sum().sum())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS1, total, pop_year, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, total, pop_year, unassigned), pretty=True)
    print(f"Milan: {years[0]} to {years[-1]}; killed by year {tot.set_index('year').fatal.astype(int).to_dict()}; injured "
          f"{int(tot.slight.sum()):,}; {unassigned} casualties without a Municipio; residents {total:,} ({pop_year}); municipi {len(g)}")
    report(web)


def meta(years, pop, pop_year, unassigned) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Milan", "country": "Italy", "country_code": "IT",
        "centre": [45.4642, 9.1900], "counts": "people",
        "boundary": {"description": "The Comune di Milano, mapped by its nine Municipi", "source": "OpenStreetMap's administrative boundaries (admin level 10)",
                     "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": pop_year, "source": f"Comune di Milano, residents by Municipio from the population register, {pop_year}", "url": POP_PAGE, "when": str(pop_year)},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed in a road accident, as the City's statistics record it", "fatal_days": None,
            "slight": "Injured: everyone hurt but not killed (the tables don't separate serious injuries)",
            "reported": "Road accidents with injuries recorded in the City of Milan's statistics, from the Polizia Locale's records",
        },
        "severity_map": {"fatal": "Morti", "slight": "Feriti"},
        "user_map": {"Other": "everyone: the tables don't say who was hurt"},
        "comparable": {"ksi": None},
        "levels": [{"key": "municipio", "label": "Municipi", "count": 9, "boundary": "Milan's nine Municipi (OpenStreetMap)"}],
        "match": "The City's own Municipio for each accident",
        "sources": [
            {"name": "Comune di Milano, incidenti stradali e persone infortunate per mese e zona di decentramento (ds177)", "url": PAGE177, "licence": "CC BY 4.0"},
            {"name": "Comune di Milano, incidenti stradali e persone infortunate per mese (ds175), for the citywide totals", "url": PAGE175, "licence": "CC BY 4.0"},
            {"name": "Comune di Milano, popolazione residente per cittadinanza e municipio (ds29)", "url": POP_PAGE, "licence": "CC BY 4.0"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "Comune di Milano (CC BY 4.0) and © OpenStreetMap contributors.",
        "caveats": [
            "2025 is left out for now: its table has the usual injuries but half the usual deaths, which looks like a provisional count.",
            "The City's tables count the people killed and injured but not whether each was walking, cycling, riding or in a vehicle, or how badly they were hurt, so the map shows deaths and all injuries for everyone together.",
            f"The totals are the City's citywide tables; {unassigned:,} of the people killed or injured have no Municipio, so they count in the totals but not on the map.",
            "The tables by Municipio start in 2020, so the map does too. The latest year's figures may still be revised.",
            f"Municipio populations are the residents in {pop_year}, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
