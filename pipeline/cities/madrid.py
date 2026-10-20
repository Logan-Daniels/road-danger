"""Madrid from the Policía Municipal's accident records (one row per person involved), by the city's 131 barrios,
with the municipal register's residents at 1 January. Years from 2019, when the records gained coordinates.
Deaths count only within 24 hours ("Fallecido 24 horas"), as in Barcelona.

    .venv/bin/python -m pipeline.cities.madrid
"""
from __future__ import annotations

import io
import re

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, CRS = "madrid", 25830
DATASET = "https://datos.madrid.es/dataset/300228-0-accidentes-trafico-detalle"
RESOURCE = DATASET + "/resource/300228-{n}-accidentes-trafico-detalle-csv/download/{f}"
FILES = {2019: (11, None), 2020: (8, None), 2021: (33, None), 2022: (5, None), 2023: (3, None), 2024: (2, None),
         2025: (1, "accidentes_trafico_policia_2025.csv")}
BARRIOS = "https://geoportal.madrid.es/fsdescargas/IDEAM_WBGEOPORTAL/LIMITES_ADMINISTRATIVOS/Barrios/Barrios.zip"
POP = ("https://datos.madrid.es/dataset/300557-0-poblacion-distrito-barrio/resource/300557-0-poblacion-distrito-barrio-csv/download/"
       "300557-0-poblacion-distrito-barrio-csv.csv")
FATAL, SERIOUS, SLIGHT = {4}, {3}, {1, 2, 5, 6, 7}  # 14 (no medical care), 77 (unknown) and blanks are not counted


def fetch(url: str, path):
    if not path.exists():
        r = requests.get(url, headers=UA, timeout=600)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def read(path) -> pd.DataFrame:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "latin-1"):
        try:
            d = pd.read_csv(io.BytesIO(raw), sep=";", dtype=str, encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    d.columns = [c.strip().lower() for c in d.columns]
    return d


def utm(s: pd.Series, digits: int) -> pd.Series:
    """Coordinates arrive with commas, dots or thousands separators depending on the year; Madrid's eastings have six
    whole digits and its northings seven, so keep the digits and put the decimal point back."""
    d = s.fillna("").astype(str).map(lambda v: re.sub(r"\D", "", v))
    return pd.to_numeric(d.str[:digits] + "." + d.str[digits:].where(d.str.len() > digits, "0"), errors="coerce").where(d.str.len() >= digits)


def road_user(p: pd.DataFrame) -> pd.Series:
    t, v = p["tipo_persona"].fillna("").str.lower(), p["tipo_vehiculo"].fillna("").str.lower()
    out = pd.Series("Car occupant", index=p.index)
    out[v.str.contains("cami|tractocami|maquinaria|patinete|vmu|tren|tranv|otros|sin especificar|semirremolque|remolque|agr[ií]cola")] = "Other"
    out[v.str.contains("autob|microb")] = "Bus passenger"
    out[v.str.contains("moto|ciclomotor|cuadriciclo")] = "Motorcyclist"
    out[v.str.contains("bicicleta")] = "Cyclist"
    out[t.str.contains("peat")] = "Pedestrian"
    return out


def people(raw) -> pd.DataFrame:
    frames = []
    for y, (n, name) in FILES.items():
        url = RESOURCE.format(n=n, f=name or f"300228-{n}-accidentes-trafico-detalle-csv.csv")
        d = read(fetch(url, raw / f"accidentes_{y}.csv"))
        code = pd.to_numeric(d["cod_lesividad"], errors="coerce")
        d = d[code.isin(FATAL | SERIOUS | SLIGHT)].assign(code=code)
        frames.append(pd.DataFrame({"year": y, "x": utm(d["coordenada_x_utm"], 6), "y": utm(d["coordenada_y_utm"], 7),
                                    "fatal": d.code.isin(FATAL).astype(int), "serious": d.code.isin(SERIOUS).astype(int),
                                    "slight": d.code.isin(SLIGHT).astype(int), "road_user": road_user(d), "case": d["num_expediente"]}))
    return pd.concat(frames, ignore_index=True)


def areas(raw) -> gpd.GeoDataFrame:
    z = gpd.read_file(f"zip://{fetch(BARRIOS, raw / 'barrios.zip')}").to_crs(CRS)
    cols = {c.lower(): c for c in z.columns}
    dis = next(cols[c] for c in cols if c in ("cod_dis", "coddistrit", "cod_distri", "coddis"))
    bar = next(cols[c] for c in cols if c in ("cod_bar", "codbarrio", "cod_barrio", "codbar"))
    name = next(cols[c] for c in cols if c in ("nombre", "nom_bar", "nombarrio", "barrio"))
    dname = next((cols[c] for c in cols if c in ("nomdis", "nom_dis", "nombredis", "distrito")), None)
    z["id"] = z[bar].astype(int).astype(str)  # district code then barrio number, as in the population table's cod_barrio
    z["name"], z["parent"] = z[name].str.strip(), (z[dname].str.strip() if dname else None)
    return z


def residents(raw) -> tuple[pd.Series, str]:
    d = read(fetch(POP, raw / "poblacion_barrio.csv"))
    year = d.fecha.str.extract(r"(\d{4})")[0].astype(int)
    d = d[year == year.max()]
    ids = d.cod_barrio.astype(int).astype(str)
    return pd.Series(pd.to_numeric(d.num_personas.str.replace(".", "", regex=False)).values, index=ids.values), d.fecha.iloc[0]


def build() -> None:
    raw, _, web = dirs(SLUG)
    z = areas(raw)
    codes = list(z["id"])
    res, when = residents(raw)
    p = people(raw)
    years = sorted(p.year.unique().tolist())
    placed, outside = points_in_areas(p.dropna(subset=["x", "y"]), "x", "y", CRS, z, ["id"], 100)
    counts = flat_counts(placed, "id", codes, years, USERS, SEVERITIES)
    pop_year = int(re.search(r"\d{4}", when).group())
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": pop_year, "when": f"municipal register, {when}"}],
        "traffic": [],
        "levels": [{"key": "barrio", "label": "Barrios", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", parent_col="parent" if z["parent"].notna().all() else None, tolerance=10)
    total = int(res.reindex(codes).fillna(0).sum())
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, total, pop_year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), total, pop_year, when), pretty=True)
    print(f"Madrid: {len(p):,} people hurt {years[0]} to {years[-1]} in {p.case.nunique():,} accidents; {len(placed):,} placed in {len(codes)} barrios "
          f"({outside:,} outside, {int(p.x.isna().sum()):,} without coordinates); killed {int(p.fatal.sum())}, serious {int(p.serious.sum())}; "
          f"deaths by user {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; residents {total:,} ({when}); unmatched population ids "
          f"{sorted(set(res.index) - set(codes))[:5]}")
    report(web)


def meta(years: list[int], n: int, pop: int, pop_year: int, when: str) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Madrid", "country": "Spain", "country_code": "ES", "nation": None,
        "centre": [40.4168, -3.7038],
        "boundary": {"description": "The municipality of Madrid (Ayuntamiento de Madrid), mapped by its 131 barrios",
                     "source": "Ayuntamiento de Madrid, Geoportal: Barrios municipales", "url": "https://datos.madrid.es/dataset/300496-0-barrios-madrid"},
        "population": {"value": pop, "year": pop_year, "source": f"Ayuntamiento de Madrid, municipal register (Padrón municipal), {when}, summed over the {n} barrios",
                       "url": "https://datos.madrid.es/dataset/300557-0-poblacion-distrito-barrio", "when": when},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 24 hours of the accident (Fallecido 24 horas)", "fatal_days": 1,
            "serious": "Admitted to hospital for more than 24 hours", "slight": "Other injuries needing medical care",
            "reported": "Accidents recorded by the Policía Municipal de Madrid",
        },
        "severity_map": {"fatal": "cod_lesividad 4", "serious": "cod_lesividad 3", "slight": "cod_lesividad 1, 2, 5, 6, 7"},
        "user_map": {"Pedestrian": "tipo_persona Peatón", "Cyclist": "bicycles, including pedal-assisted", "Motorcyclist": "motorcycles, mopeds and quadricycles",
                     "Car occupant": "cars, SUVs, vans and other light vehicles", "Bus passenger": "buses and minibuses",
                     "Other": "lorries, e-scooters and other personal vehicles, machinery, trains and unknown"},
        "comparable": {"ksi": None},
        "levels": [{"key": "barrio", "label": "Barrios", "count": n, "boundary": "Madrid's 131 barrios"}],
        "match": "People placed in the barrio their accident's coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Ayuntamiento de Madrid, Accidentes de tráfico de la ciudad de Madrid", "url": DATASET, "licence": "Creative Commons Attribution 4.0"},
            {"name": "Ayuntamiento de Madrid, Población por distrito y barrio a 1 de enero", "url": "https://datos.madrid.es/dataset/300557-0-poblacion-distrito-barrio",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "Ayuntamiento de Madrid, Geoportal: Barrios municipales", "url": "https://datos.madrid.es/dataset/300496-0-barrios-madrid",
             "licence": "Creative Commons Attribution 4.0"},
        ],
        "attribution": "Ayuntamiento de Madrid, licensed under CC BY 4.0.",
        "caveats": [
            "Deaths count only if they happen within 24 hours of the accident, so Madrid's figures run below those of cities that count 30 days.",
            "Accidents on the M-30 ring road's tunnels and some major roads may be recorded by other bodies and missing here.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
