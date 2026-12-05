"""Vienna from the City of Vienna's statistics (MA 23, from Statistik Austria's road accident statistics): people
injured and killed in road accidents in each of the 23 Gemeindebezirke, 2011 onwards, with the districts' residents
and boundaries from the City's open data. The tables count people, not accidents, but don't split serious from
slight injuries or say who was hurt, so the map has deaths and all injuries, for everyone together.

    .venv/bin/python -m pipeline.cities.vienna
"""
from __future__ import annotations

import re

import geopandas as gpd
import pandas as pd

from ..common.export import report, write_areas, write_json
from ..common.fetch import fetch
from ..common.schema import SCHEMA_VERSION, dirs
from ..common.summary import summarize

SLUG = "vienna"
OGD = "https://www.wien.gv.at/downloads/ma23/ogd"
CASUALTIES = f"{OGD}/tab-3-3-2-verke.xlsx"  # Straßenverkehrsunfälle - Verunglückte Personen nach Geschlecht und Gemeindebezirken
POPULATION = f"{OGD}/tab-5-1-2-bevoe.xlsx"  # Bevölkerung nach Bezirken, yearly since 2002
STATS_PAGE = "https://www.wien.gv.at/statistik/verkehr-wohnen/strassen/"
POP_PAGE = "https://www.wien.gv.at/statistik/bevoelkerung/bevoelkerungsstand/"
WFS = ("https://data.wien.gv.at/daten/geo?service=WFS&request=GetFeature&version=1.1.0&typeName=ogdwien:BEZIRKSGRENZEOGD"
       "&srsName=EPSG:4326&outputFormat=json")
WFS_PAGE = "https://web.archive.org/web/20241209055627/https://www.data.gv.at/katalog/dataset/stadt-wien_bezirksgrenzenwien"
SEVS, USERS1, CRS = ["fatal", "slight"], ["Other"], 31256  # MGI / Austria GK East


def num(v) -> int:
    s = str(v).strip().replace(" ", "").replace(".0", "")
    return int(s) if s.isdigit() else 0


def casualties(path) -> dict[int, dict[int, tuple[int, int]]]:
    """{year: {district number: (killed, injured)}}, from each year's sheet."""
    x = pd.ExcelFile(path, engine="calamine")
    out = {}
    for sheet in x.sheet_names:
        if not re.fullmatch(r"20\d\d", sheet.strip()):
            continue
        d = x.parse(sheet, header=None)
        head = next(i for i, r in d.iterrows() if any("Getötete" in str(v) for v in r.values))
        hr = [str(v) for v in d.iloc[head].values]
        hurt = next(j for j, v in enumerate(hr) if v.startswith("Verletzte"))
        dead = next(j for j, v in enumerate(hr) if v.startswith("Getötete"))
        rows = {}
        for _, r in d.iloc[head + 1:].iterrows():
            m = re.match(r"\s*(\d{1,2})\.\s", str(r.iloc[0]))
            if m:
                rows[int(m.group(1))] = (num(r.iloc[dead]), num(r.iloc[hurt]))
        if len(rows) == 23:
            out[int(sheet)] = rows
    return dict(sorted(out.items()))


def population(path) -> tuple[dict[int, int], str]:
    d = pd.read_excel(path, engine="calamine", header=None)
    is_year = lambda v: re.fullmatch(r"(19|20)\d\d(\.0)?", str(v).strip()) is not None  # noqa: E731
    head = next(i for i, r in d.iterrows() if sum(is_year(v) for v in r.values) >= 5)
    years = [str(v) for v in d.iloc[head].values]
    col = max(j for j, v in enumerate(years) if is_year(v))
    pop = {}
    for _, r in d.iloc[head + 1:].iterrows():
        m = re.match(r"\s*(\d{1,2})\.\s", str(r.iloc[0]))
        if m:
            pop[int(m.group(1))] = num(r.iloc[col])
    return pop, re.search(r"\d{4}", years[col]).group(0)


def build() -> None:
    raw, _, web = dirs(SLUG)
    cas = casualties(fetch(CASUALTIES, raw / "tab-3-3-2-verke.xlsx"))
    years = sorted(cas)
    pop, pop_year = population(fetch(POPULATION, raw / "tab-5-1-2-bevoe.xlsx"))
    g = gpd.read_file(fetch(WFS, raw / "bezirke.geojson")).to_crs(CRS)
    g["id"], g["name"] = g["BEZNR"].astype(int).astype(str), g["NAMEK"]
    areas = {}
    for _, r in g.sort_values("BEZNR").iterrows():
        k = int(r["BEZNR"])
        c = []
        for y in years:
            killed, injured = cas[y][k]
            c += [killed, injured]
        areas[str(k)] = {"pop": [pop.get(k, 0)], "c": c}
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS1, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": int(pop_year), "when": f"{pop_year} (Stadt Wien)"}],
        "traffic": [], "levels": [{"key": "bezirk", "label": "Bezirke", "file": "areas.geojson", "roads": {}, "areas": areas}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    tot = pd.DataFrame([{"year": y, "road_user": "Other", "fatal": sum(v[0] for v in cas[y].values()),
                         "slight": sum(v[1] for v in cas[y].values())} for y in years])
    total = sum(pop.values())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS1, total, int(pop_year), ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, total, pop_year), pretty=True)
    print(f"Vienna: {years[0]} to {years[-1]}; killed by year { {y: int(tot.loc[tot.year == y, 'fatal'].sum()) for y in years} }; "
          f"residents {total:,} ({pop_year})")
    report(web)


def meta(years, pop, pop_year) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Vienna", "country": "Austria", "country_code": "AT",
        "centre": [48.2082, 16.3738], "counts": "people",
        "boundary": {"description": "The City of Vienna, mapped by its 23 Gemeindebezirke", "source": "Stadt Wien, Bezirksgrenzen (Open Government Data)", "url": WFS_PAGE},
        "population": {"value": pop, "year": int(pop_year), "source": f"Stadt Wien (MA 23), population by district, {pop_year}", "url": POP_PAGE, "when": pop_year},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed: died within 30 days of the accident", "fatal_days": 30,
            "slight": "Injured: everyone hurt but not killed (the tables don't separate serious injuries)",
            "reported": "Road accidents with personal injury recorded by the police (Statistik Austria's road accident statistics)",
        },
        "severity_map": {"fatal": "Getötete Personen", "slight": "Verletzte Personen"},
        "user_map": {"Other": "everyone: the district tables don't say who was hurt"},
        "comparable": {"ksi": None},
        "levels": [{"key": "bezirk", "label": "Bezirke", "count": 23, "boundary": "Vienna's 23 Gemeindebezirke (Stadt Wien)"}],
        "match": "The statistics office's own district for each person killed or injured",
        "sources": [
            {"name": "Stadt Wien (MA 23 Wirtschaft, Arbeit und Statistik), Straßenverkehrsunfälle: Verunglückte Personen nach Geschlecht und Gemeindebezirken, from Statistik Austria",
             "url": STATS_PAGE, "licence": "Creative Commons Attribution 4.0"},
            {"name": "Stadt Wien (MA 23), Bevölkerung nach Bezirken", "url": POP_PAGE, "licence": "Creative Commons Attribution 4.0"},
            {"name": "Stadt Wien, Bezirksgrenzen Wien (WFS)", "url": WFS_PAGE, "licence": "Creative Commons Attribution 4.0"},
        ],
        "attribution": "Stadt Wien (data.wien.gv.at) and Statistik Austria.",
        "caveats": [
            "The City's district tables count people killed and injured, but don't separate serious from slight injuries or say whether each was walking, cycling, riding or in a vehicle, so the map shows deaths and all injuries for everyone together.",
            f"District populations are the residents in {pop_year}, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
