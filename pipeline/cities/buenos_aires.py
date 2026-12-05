"""Buenos Aires (the Autonomous City, CABA) from the city's road safety observatory (OMSV): one row per victim of an
injury crash, 2019 to 2025, with the crash's comuna and coordinates, by comuna, with the 2022 Census population.

Deaths count within 30 days. Serious means admitted to hospital for at least 24 hours (from the observatory's own
survey of the city's 14 acute hospitals); every other victim counts as slight.

    .venv/bin/python -m pipeline.cities.buenos_aires
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, START, LAST = "buenos-aires", 2019, 2025
BASE = "https://cdn.buenosaires.gob.ar/datosabiertos/datasets/transporte-y-obras-publicas/victimas-siniestros-viales/"
COMUNAS = "https://cdn.buenosaires.gob.ar/datosabiertos/datasets/innovacion-transformacion-digital/comunas/comunas.geojson"
PAGE = "https://data.buenosaires.gob.ar/dataset/victimas-siniestros-viales"
# INDEC, Censo Nacional de Población, Hogares y Viviendas 2022 (18 May 2022), resident population by comuna,
# as published by the city's statistics institute (IECBA); the comunas sum to the city's 3,121,707.
CENSUS_2022 = {1: 223_554, 2: 161_645, 3: 196_240, 4: 229_240, 5: 194_271, 6: 203_043, 7: 215_896, 8: 204_367,
               9: 169_063, 10: 173_004, 11: 204_601, 12: 236_887, 13: 264_385, 14: 248_635, 15: 196_876}
USER = {"PEATON": "Pedestrian", "BICICLETA": "Cyclist", "MOTO": "Motorcyclist", "AUTO": "Car occupant", "TAXI": "Car occupant",
        "UTILITARIO": "Car occupant", "TRANSPORTE PUBLICO": "Bus passenger"}
SEV = {"MORTAL": "fatal", "GRAVE": "serious", "LEVE": "slight"}


def fetch(raw, name: str):
    f = raw / name
    if not f.exists():
        r = requests.get(BASE + name if not name.endswith(".geojson") else COMUNAS, headers={"User-Agent": "Mozilla/5.0"}, timeout=600)
        r.raise_for_status()
        f.write_bytes(r.content)
    return f


def victims(raw, comunas: gpd.GeoDataFrame) -> pd.DataFrame:
    v = pd.read_csv(fetch(raw, "siniestros_viales_victimas.csv"), sep=";", encoding="utf-8-sig", dtype=str)
    h = pd.read_csv(fetch(raw, "siniestros_viales_hechos.csv"), sep=";", encoding="utf-8-sig", dtype=str)
    h["comuna"] = pd.to_numeric(h["comuna_siniestro"].str.extract(r"(\d+)")[0], errors="coerce")
    lon, lat = pd.to_numeric(h["longitud_siniestro"], errors="coerce"), pd.to_numeric(h["latitud_siniestro"], errors="coerce")
    miss = h["comuna"].isna() & lon.notna() & lat.notna()
    if miss.any():  # crashes with coordinates but no comuna: place them by point in polygon
        pts = gpd.GeoDataFrame(index=h.index[miss], geometry=gpd.points_from_xy(lon[miss], lat[miss]), crs=4326)
        hit = gpd.sjoin(pts, comunas[["comuna", "geometry"]].to_crs(4326), predicate="within", how="left")
        h.loc[hit.index, "comuna"] = hit["comuna"].values
    m = v.merge(h[["id_siniestro", "comuna"]], on="id_siniestro", how="left")
    sev = m["GRAVEdad_victima"].str.strip().str.upper().map(SEV)
    p = pd.DataFrame({
        "year": pd.to_numeric(m["anio_siniestro"], errors="coerce"),
        "id": m["comuna"].map(lambda c: str(int(c)) if pd.notna(c) else None),
        "road_user": m["modo_desplazamiento_victima"].str.strip().str.upper().map(USER).fillna("Other"),
    })
    for s in SEVERITIES:
        p[s] = (sev == s).astype(int)
    return p[p.year.between(START, LAST) & sev.notna()]


def build() -> None:
    raw, _, web = dirs(SLUG)
    g = gpd.read_file(fetch(raw, "comunas.geojson")).set_crs(4326, allow_override=True)
    g["comuna"] = g["comuna"].astype(int)
    g["id"], g["name"] = g["comuna"].astype(str), "Comuna " + g["comuna"].astype(str)
    g = g.to_crs(22185)  # POSGAR 94 / Argentina 5, in metres
    p = victims(raw, g)
    codes = sorted(g["id"], key=int)
    years = list(range(START, LAST + 1))
    placed = p[p["id"].isin(codes)]
    counts = flat_counts(placed, "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "2022 Census"}],
        "traffic": [],
        "levels": [{"key": "comunas", "label": "Comunas", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [CENSUS_2022[int(k)]], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=10)
    total = sum(CENSUS_2022.values())
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, total, 2022, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), total, len(p), len(placed)), pretty=True)
    print(f"Buenos Aires: {len(p):,} victims ({int(p.fatal.sum())} killed, {int(p.serious.sum()):,} serious), {len(placed):,} placed in "
          f"{len(codes)} comunas; deaths by user {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; by year "
          f"{p.groupby('year')['fatal'].sum().astype(int).to_dict()}")
    report(web)


def meta(years: list[int], n: int, pop: int, victims_n: int, placed: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Buenos Aires", "country": "Argentina", "country_code": "AR", "nation": None,
        "centre": [-34.6118, -58.4173],
        "boundary": {"description": "The Autonomous City of Buenos Aires (CABA), mapped by its 15 comunas",
                     "source": "Buenos Aires Data, Comunas", "url": "https://data.buenosaires.gob.ar/dataset/comunas"},
        "population": {"value": pop, "year": 2022, "source": "INDEC, 2022 Census, resident population by comuna (as published by IECBA)",
                       "url": "https://www.estadisticaciudad.gob.ar/eyc/publicaciones/crecimiento-de-la-poblacion-ciudad-de-buenos-aires-ano-2022/",
                       "when": "18 May 2022"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash", "fatal_days": 30,
            "serious": "Admitted to hospital for at least 24 hours (from the observatory's survey of the city's acute hospitals)",
            "slight": "Every other injured victim", "reported": "Injury crashes from Policía de la Ciudad case files, with deaths checked against health, motorway and court records",
        },
        "severity_map": {"fatal": "gravedad MORTAL", "serious": "GRAVE", "slight": "LEVE"},
        "user_map": {"Pedestrian": "PEATON", "Cyclist": "BICICLETA", "Motorcyclist": "MOTO", "Car occupant": "AUTO, TAXI, UTILITARIO",
                     "Bus passenger": "TRANSPORTE PUBLICO", "Other": "trucks, police and other vehicles, e-scooters, and victims whose mode wasn't recorded (SD)"},
        "comparable": {"ksi": None},
        "levels": [{"key": "comunas", "label": "Comunas", "count": n, "boundary": "Buenos Aires's 15 comunas"}],
        "match": f"{placed:,} of {victims_n:,} victims placed in a comuna (the comuna recorded for the crash, or its coordinates when that's missing)",
        "sources": [
            {"name": "Observatorio de Movilidad y Seguridad Vial (GCBA), Siniestros viales 2019 to 2025: victims and crashes", "url": PAGE, "licence": "Creative Commons Attribution"},
            {"name": "INDEC, Censo Nacional de Población, Hogares y Viviendas 2022, by comuna", "url": "https://censo.gob.ar/", "licence": "Open, with attribution"},
            {"name": "Buenos Aires Data, Comunas (boundaries)", "url": "https://data.buenosaires.gob.ar/dataset/comunas", "licence": "Creative Commons Attribution"},
        ],
        "attribution": "Gobierno de la Ciudad de Buenos Aires (Buenos Aires Data, CC BY) and INDEC.",
        "caveats": [
            "In 2019 most records don't say who was hurt, so nearly everyone that year counts under Other; road users are recorded from 2020.",
            "Serious injuries come from the observatory's hospital survey, so their number swings from year to year (170 in 2020, 711 in 2025) more than the roads can explain; fatal and slight counts are steadier.",
            "About a third of victims have no recorded mode of travel and count as Other; nearly all of them were slightly hurt, so shares of deaths by road user are reliable but shares of all casualties aren't.",
            "Residents are from the 2022 Census; the city's population has changed little since.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
