"""São Paulo (the municipality) from the state's Infosiga records of everyone killed or injured in crashes, 2015
onwards, mapped by the city's 96 districts (distritos) with their 2022 Census residents.

Each person's record links to the crash, which has coordinates; districts come from OpenStreetMap (admin level 9, with
IBGE district codes) and their residents from IBGE's table 9923.

    .venv/bin/python -m pipeline.cities.saopaulo
"""
from __future__ import annotations

import zipfile

import geopandas as gpd
import numpy as np
import pandas as pd

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch, get_json
from ..common.geo import points_in_areas
from ..common.germany import _rings, overpass
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, IBGE = "saopaulo", "3550308"
ZIP = "https://infosiga.detran.sp.gov.br/painel/download/file/dados_infosiga.zip"
IBGE_POP = "https://servicodados.ibge.gov.br/api/v3/agregados/4714/periodos/2022/variaveis/93"
IBGE_DISTRICTS = "https://servicodados.ibge.gov.br/api/v3/agregados/9923/periodos/2022/variaveis/93"
MODES = {"PEDESTRE": "Pedestrian", "BICICLETA": "Cyclist", "MOTOCICLETA": "Motorcyclist", "AUTOMOVEL": "Car occupant", "ONIBUS": "Bus passenger"}
CRS = 31983  # SIRGAS 2000 / UTM zone 23S


def read(f: zipfile.ZipFile, prefix: str, cols: list[str]) -> pd.DataFrame:
    parts = []
    for name in sorted(n for n in f.namelist() if n.startswith(prefix)):
        for ch in pd.read_csv(f.open(name), sep=";", encoding="latin-1", dtype=str, chunksize=500_000, usecols=cols):
            parts.append(ch[ch["cod_ibge"].str.strip() == IBGE])
    return pd.concat(parts, ignore_index=True)


def districts(raw) -> gpd.GeoDataFrame:
    q = (f'[out:json][timeout:240];area["IBGE:GEOCODIGO"="{IBGE}"]["boundary"="administrative"]->.a;'
         'relation(area.a)["boundary"="administrative"]["admin_level"="9"];out geom;')
    rows = []
    for e in overpass(q, raw / "osm_sp_distritos.json").get("elements", []):
        t = e.get("tags", {})
        code = str(t.get("IBGE:GEOCODIGO", ""))
        if e.get("type") != "relation" or not code.startswith(IBGE):
            continue
        shell, hole = _rings(e.get("members", []), "outer"), _rings(e.get("members", []), "inner")
        rows.append({"id": code, "name": t.get("name"), "geometry": shell.difference(hole) if hole is not None and not hole.is_empty else shell})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    d = get_json(IBGE_DISTRICTS, {"localidades": f"N10[N6[{IBGE}]]", "classificacao": "1[6795]"})
    pop = {x["localidade"]["id"]: int(x["serie"]["2022"]) for x in d[0]["resultados"][0]["series"]}
    g["resident"] = g["id"].map(pop).fillna(0).astype(int)
    return g


def main() -> None:
    raw, _, web = dirs(SLUG)
    z = fetch(ZIP, raw / "dados_infosiga.zip")
    with zipfile.ZipFile(z) as f:
        p = read(f, "pessoas_", ["id_sinistro", "cod_ibge", "ano_sinistro", "gravidade_lesao", "modo_transporte_vitima", "tempo_sinistro_obito"])
        s = read(f, "sinistros_", ["id_sinistro", "cod_ibge", "latitude", "longitude"])
    g = p["gravidade_lesao"].fillna("").str.strip().str.upper()
    p["fatal"], p["serious"], p["slight"] = (g == "FATAL").astype(float), (g == "GRAVE").astype(float), (g == "LEVE").astype(float)
    p = p[p[["fatal", "serious", "slight"]].sum(axis=1) > 0].copy()
    p["year"] = pd.to_numeric(p["ano_sinistro"], errors="coerce")
    p["road_user"] = p["modo_transporte_vitima"].fillna("").str.strip().str.upper().map(MODES).fillna("Other")
    days = pd.to_numeric(p.loc[p["fatal"] > 0, "tempo_sinistro_obito"], errors="coerce")
    counts = p.groupby("year")["fatal"].sum()
    last = int(counts.index.max()) - 1  # the latest year is still in progress
    years = list(range(2015, last + 1))
    p = p[p["year"].isin(years)]
    d = get_json(IBGE_POP, {"localidades": f"N6[{IBGE}]"})
    pop = int(d[0]["resultados"][0]["series"][0]["serie"]["2022"])

    # the map: each person at their crash's coordinates, in the district they fall in
    for c in ("latitude", "longitude"):
        s[c] = pd.to_numeric(s[c].str.replace(",", ".", regex=False), errors="coerce")
    s = s.drop_duplicates("id_sinistro")
    p = p.merge(s[["id_sinistro", "latitude", "longitude"]], on="id_sinistro", how="left")
    ok = p.latitude.between(-24.1, -23.3) & p.longitude.between(-47.0, -46.3)
    dist = districts(raw)
    pts, outside = points_in_areas(p[ok], "longitude", "latitude", 4326, dist[["id", "geometry"]], ["id"], 100)
    ids = sorted(dist["id"])
    cnt = flat_counts(pts, "id", ids, years, USERS, SEVERITIES)
    res = dist.set_index("id")["resident"]
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2022, "when": "2022 Census (IBGE)"}],
        "traffic": [], "levels": [{"key": "distrito", "label": "Distritos", "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(res.get(k, 0))], "c": cnt[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(dist, web / "areas.geojson", "id", "name", tolerance=15)
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, pop, 2022, ksi=True), pretty=True)
    placed = {k: float(pts[k].sum()) for k in SEVERITIES}
    total = {k: float(p[k].sum()) for k in SEVERITIES}
    hurt = p.groupby("year")[["serious", "slight"]].sum().sum(axis=1)
    first = int(hurt[hurt > 0].index.min())  # Infosiga's injury records begin later than its deaths
    write_json(web / "meta.json", meta(years, pop, int(np.nanmax(days)) if len(days) else None, placed, total, int(res.sum()), first), pretty=True)
    print(f"São Paulo: deaths by year {p.groupby('year')['fatal'].sum().astype(int).to_dict()}; serious by year "
          f"{p.groupby('year')['serious'].sum().astype(int).to_dict()}; placed {placed} of {total} ({outside:,} outside); "
          f"districts {len(dist)} with {int(res.sum()):,} residents; 2022 Census population {pop:,}")
    report(web)


def meta(years: list[int], pop: int, max_days: int | None, placed: dict, total: dict, district_pop: int, first: int) -> dict:
    share = lambda k: placed[k] / total[k] * 100 if total[k] else 0  # noqa: E731
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "São Paulo", "country": "Brazil", "country_code": "BR", "nation": "São Paulo state",
        "centre": [-23.5505, -46.6333], "counts": "people",
        "boundary": {"description": "The municipality of São Paulo (IBGE code 3550308), mapped by its 96 districts",
                     "source": "OpenStreetMap's district boundaries (admin level 9, with IBGE district codes)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": 2022, "source": "IBGE, 2022 Census (table 4714), municipality of São Paulo; districts from table 9923",
                       "url": "https://sidra.ibge.gov.br/tabela/9923"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash, as Infosiga SP counts deaths", "fatal_days": 30,
            "serious": "Serious injury (grave), as recorded by the police or health services", "slight": "Minor injury (leve)",
            "reported": "Crashes with victims in the municipality of São Paulo recorded in Infosiga SP (police, health and traffic agency records)",
        },
        "severity_map": {"fatal": "gravidade_lesao FATAL", "serious": "GRAVE", "slight": "LEVE"},
        "user_map": {"Pedestrian": "PEDESTRE", "Cyclist": "BICICLETA", "Motorcyclist": "MOTOCICLETA", "Car occupant": "AUTOMOVEL",
                     "Bus passenger": "ONIBUS", "Other": "trucks, other vehicles and unknown"},
        "comparable": {"ksi": None},
        "levels": [{"key": "distrito", "label": "Distritos", "count": 96, "boundary": "São Paulo's 96 districts (OpenStreetMap, IBGE codes)"}],
        "match": "Each person placed at their crash's coordinates, in the district they fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Detran-SP, Infosiga SP: people, crashes and vehicles", "url": "https://dadosabertos.sp.gov.br/dataset/sinistros-infosiga",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "IBGE, 2022 Census population by municipality (table 4714) and district (table 9923), through the IBGE aggregates API",
             "url": "https://servicodados.ibge.gov.br/api/docs/agregados", "licence": "IBGE open data terms"},
            {"name": "OpenStreetMap, district boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "Detran-SP, Infosiga SP (CC BY 4.0); IBGE; © OpenStreetMap contributors.",
        "caveats": [
            f"The map places each person at their crash's coordinates: {share('fatal'):.0f}% of the people killed, {share('serious'):.0f}% of those seriously injured and {share('slight'):.0f}% of those slightly injured have a crash location inside the city. The rest count in the totals but not on the map.",
            *([f"Infosiga records injuries only from {first}: for {years[0]} to {first - 1} it has deaths alone, so the injury figures on the map start in {first}."] if first > years[0] else []),
            f"District populations are the 2022 Census residents ({district_pop:,} in the 96 districts), used for every year.",
            *([f"The longest time from crash to death in the records is {max_days} days."] if max_days else []),
        ],
    }


if __name__ == "__main__":
    main()
