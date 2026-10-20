"""Mexico City from INEGI's statistics of road accidents in urban areas (ATUS), by alcaldía, with each accident's
people killed and injured as drivers, passengers, pedestrians, cyclists and others; residents from the 2020 Census
(ITER) and the 16 alcaldías' boundaries from OpenStreetMap.

ATUS counts deaths at the scene of the accident, not deaths in hospital afterwards, so its deaths are fewer than
30-day counts elsewhere; the page says so.

    .venv/bin/python -m pipeline.cities.mexicocity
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
from ..common.schema import ROOT, SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

SLUG = "mexicocity"
ATUS = "https://www.inegi.org.mx/contenidos/programas/accidentes/datosabiertos/atus_anual_csv.zip"
ATUS_PAGE = "https://www.inegi.org.mx/programas/accidentes/"
ITER = "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/iter/iter_09_cpv2020_csv.zip"
ITER_PAGE = "https://www.inegi.org.mx/programas/ccpv/2020/"
RAW = ROOT / "data" / "raw" / "mx"
SEVS, CRS, START = ["fatal", "slight"], 6372, 2015  # Mexico ITRF2008 / LCC
PARTS = {"COND": "driver", "PASA": "passenger", "PEAT": "Pedestrian", "CICL": "Cyclist", "OTRO": "Other", "NE": "Other"}


def accidents() -> pd.DataFrame:
    """Mexico City's accidents (state 09) from every year's file, cut once to Parquet; the national zip is deleted."""
    cut = RAW / "atus_cdmx.parquet"
    if not cut.exists():
        z = fetch(ATUS, RAW / "atus_anual_csv.zip")
        parts = []
        with zipfile.ZipFile(z) as f:
            for n in f.namelist():
                m = re.search(r"atus_anual_(\d{4})\.csv$", n, re.I)
                if not m or int(m.group(1)) < START:
                    continue
                # index_col=False: the 2015 to 2021 files have a trailing comma on every row, which pandas would
                # otherwise take as an extra column and shift every name by one
                d = pd.read_csv(io.BytesIO(f.read(n)), encoding="utf-8-sig", encoding_errors="replace", dtype=str,
                                index_col=False, low_memory=False)
                d.columns = [c.strip().upper() for c in d.columns]
                d = d.apply(lambda col: col.str.strip())  # the 2022 and 2023 files start some values with a tab
                d = d[pd.to_numeric(d["ID_ENTIDAD"], errors="coerce") == 9]
                parts.append(d)
                print(f"  {n}: {len(d):,} accidents in Mexico City")
        pd.concat(parts, ignore_index=True).to_parquet(cut, index=False)
        z.unlink()
    return pd.read_parquet(cut)


def people(a: pd.DataFrame) -> pd.DataFrame:
    """One row per accident and road user, with deaths and injuries. Drivers and passengers in an accident with a
    motorcycle count as motorcyclists, and the others as car occupants (ATUS doesn't say which vehicle each was in)."""
    a = a.copy()
    a["year"] = pd.to_numeric(a["ANIO"], errors="coerce").astype("Int64")
    a["mun"] = pd.to_numeric(a["ID_MUNICIPIO"], errors="coerce").astype("Int64")
    moto = pd.to_numeric(a.get("MOTOCICLET", 0), errors="coerce").fillna(0) > 0
    rows = []
    for key, user in PARTS.items():
        dead = pd.to_numeric(a.get(f"{key}MUERTO", 0), errors="coerce").fillna(0)
        hurt = pd.to_numeric(a.get(f"{key}HERIDO", 0), errors="coerce").fillna(0)
        if user in ("driver", "passenger"):
            u = pd.Series("Car occupant", index=a.index).where(~moto, "Motorcyclist")
        else:
            u = pd.Series(user, index=a.index)
        rows.append(pd.DataFrame({"year": a["year"], "mun": a["mun"], "road_user": u, "fatal": dead, "slight": hurt}))
    p = pd.concat(rows, ignore_index=True)
    return p[(p.fatal + p.slight) > 0].dropna(subset=["year", "mun"])


def alcaldias() -> gpd.GeoDataFrame:
    q = ('[out:json][timeout:180];area["ISO3166-2"="MX-CMX"]["boundary"="administrative"]->.a;'
         'relation(area.a)["boundary"="administrative"]["admin_level"="6"];out geom;')
    rows = []
    for e in overpass(q, RAW / "osm_cdmx_alcaldias.json").get("elements", []):
        t = e.get("tags", {})
        code = str(t.get("ref:INEGI") or t.get("INEGI:MUNID") or t.get("ref") or "")
        if e.get("type") != "relation" or not re.fullmatch(r"09\d{3}", code):
            continue
        shell, hole = _rings(e.get("members", []), "outer"), _rings(e.get("members", []), "inner")
        rows.append({"id": str(int(code[2:])), "name": t.get("name"),
                     "geometry": shell.difference(hole) if hole is not None and not hole.is_empty else shell})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    return g


def population() -> dict[str, int]:
    with zipfile.ZipFile(fetch(ITER, RAW / "iter_09_cpv2020_csv.zip")) as f:
        n = next(x for x in f.namelist() if "conjunto_de_datos_iter" in x.lower())
        d = pd.read_csv(io.BytesIO(f.read(n)), encoding="utf-8-sig", low_memory=False)
    d.columns = [c.upper() for c in d.columns]
    tot = d[(pd.to_numeric(d["MUN"], errors="coerce") > 0) & (pd.to_numeric(d["LOC"], errors="coerce") == 0)]
    return {str(int(r.MUN)): int(r.POBTOT) for r in tot.itertuples()}


def build() -> None:
    _, _, web = dirs(SLUG)
    RAW.mkdir(parents=True, exist_ok=True)
    p = people(accidents())
    years = sorted(int(y) for y in p.year.unique() if y >= START)
    p = p[p.year.isin(years)]
    g = alcaldias()
    pop = population()
    ids = sorted(g["id"], key=int)
    by = p.groupby(["mun", "year", "road_user"])[SEVS].sum()
    areas = {}
    for k in ids:
        c = []
        for y in years:
            for u in USERS:
                for s in SEVS:
                    key = (int(k), y, u)
                    c.append(float(by.at[key, s]) if key in by.index else 0.0)
        areas[k] = {"pop": [pop.get(k, 0)], "c": c}
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2020, "when": "2020 Census (INEGI)"}],
        "traffic": [], "levels": [{"key": "alcaldia", "label": "Alcaldías", "file": "areas.geojson", "roads": {}, "areas": areas}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=15)
    tot = p.groupby(["year", "road_user"])[SEVS].sum().reset_index()
    total = sum(pop.values())
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, 2020, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(years, total), pretty=True)
    dead = p.groupby("year").fatal.sum().astype(int).to_dict()
    print(f"Mexico City: {years[0]} to {years[-1]}; killed at the scene by year {dead}; by road user "
          f"{p.groupby('road_user').fatal.sum().astype(int).to_dict()}; residents {total:,}; alcaldías {len(g)}")
    report(web)


def meta(years, pop) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Mexico City", "country": "Mexico", "country_code": "MX",
        "centre": [19.4326, -99.1332], "counts": "people",
        "boundary": {"description": "Mexico City (Ciudad de México), mapped by its 16 alcaldías",
                     "source": "OpenStreetMap's administrative boundaries (admin level 6, with INEGI codes)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": 2020, "source": "INEGI, 2020 Census of Population and Housing (ITER): residents by alcaldía",
                       "url": ITER_PAGE, "when": "15 March 2020"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed at the scene of the accident (INEGI's urban accident statistics don't count later deaths in hospital)",
            "fatal_days": None,
            "slight": "Injured: everyone hurt but not killed at the scene (the statistics don't separate serious injuries)",
            "reported": "Road accidents in urban and suburban areas recorded by the authorities and compiled by INEGI (ATUS)",
        },
        "severity_map": {"fatal": "*MUERTO (drivers, passengers, pedestrians, cyclists, others)", "slight": "*HERIDO"},
        "user_map": {"Pedestrian": "PEATMUERTO, PEATHERIDO", "Cyclist": "CICLMUERTO, CICLHERIDO",
                     "Motorcyclist": "drivers and passengers in accidents involving a motorcycle",
                     "Car occupant": "drivers and passengers in every other accident (cars, buses, trucks and the rest)",
                     "Other": "other and unspecified people (OTRO, NE)", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": "alcaldia", "label": "Alcaldías", "count": 16, "boundary": "Mexico City's 16 alcaldías (OpenStreetMap, INEGI codes)"}],
        "match": "INEGI's own alcaldía for each accident",
        "sources": [
            {"name": "INEGI, Accidentes de tránsito terrestre en zonas urbanas y suburbanas (ATUS), open data", "url": ATUS_PAGE, "licence": "INEGI terms of free use (Términos de libre uso)"},
            {"name": "INEGI, Censo de Población y Vivienda 2020, ITER (Ciudad de México)", "url": ITER_PAGE, "licence": "INEGI terms of free use"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "INEGI (ATUS; Censo de Población y Vivienda 2020) and © OpenStreetMap contributors.",
        "caveats": [
            "INEGI counts people killed at the scene, not those who die later in hospital, so Mexico City's deaths are fewer than they would be on the 30-day count most cities here use, and its rate isn't directly comparable.",
            "The statistics count people killed and injured as drivers, passengers, pedestrians, cyclists and others, but not which vehicle each driver or passenger was in: those in accidents involving a motorcycle count as motorcyclists, and the rest as car occupants.",
            "INEGI's files record about twice as many accidents in Mexico City from 2022 (7,596) as in 2021 (3,583), more likely from wider reporting than from more crashes; deaths at the scene rose less, from 171 to 255.",
            "Alcaldía populations are the 2020 Census residents, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
