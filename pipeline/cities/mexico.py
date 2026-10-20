"""Mexican cities from INEGI's statistics of road accidents in urban areas (ATUS), by alcaldía or municipality, with
each accident's people killed and injured as drivers, passengers, pedestrians, cyclists and others; residents from the
2020 Census (ITER) and the boundaries from OpenStreetMap (admin level 6, with INEGI codes).

ATUS counts deaths at the scene of the accident, not deaths in hospital afterwards, so its deaths are fewer than
30-day counts elsewhere; the page says so.

    .venv/bin/python -m pipeline.cities.mexico mexicocity guadalajara
"""
from __future__ import annotations

import io
import re
import sys
import unicodedata
import zipfile

import geopandas as gpd
import pandas as pd

from ..common.export import report, write_areas, write_json
from ..common.fetch import fetch
from ..common.germany import _rings, overpass
from ..common.schema import ROOT, SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

ATUS = "https://www.inegi.org.mx/contenidos/programas/accidentes/datosabiertos/atus_anual_csv.zip"
ATUS_PAGE = "https://www.inegi.org.mx/programas/accidentes/"
ITER = "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/iter/iter_{state:02d}_cpv2020_csv.zip"
ITER_PAGE = "https://www.inegi.org.mx/programas/ccpv/2020/"
RAW = ROOT / "data" / "raw" / "mx"
SEVS, CRS, START = ["fatal", "slight"], 6372, 2015  # Mexico ITRF2008 / LCC
STATES = (9, 14, 19, 15)  # the states kept in the cut: Ciudad de México, Jalisco, Nuevo León, Estado de México
CITIES = {
    "mexicocity": {"name": "Mexico City", "state": 9, "iso": "MX-CMX", "munis": None, "centre": [19.4326, -99.1332],
                   "level": "alcaldia", "label": "Alcaldías", "unit": "alcaldía", "pop_label": "Alcaldía", "osm": "osm_cdmx_alcaldias.json",
                   "boundary": "Mexico City (Ciudad de México), mapped by its 16 alcaldías"},
    "guadalajara": {"name": "Guadalajara", "state": 14, "iso": "MX-JAL", "munis": [2, 39, 44, 51, 70, 97, 98, 101, 120, 124],
                    "centre": [20.6597, -103.3496], "level": "municipio", "label": "Municipalities", "unit": "municipality", "pop_label": "Municipal",
                    "osm": "osm_guadalajara_municipios.json", "start": 2018,
                    "boundary": "The Guadalajara Metropolitan Area (Área Metropolitana de Guadalajara), mapped by its ten municipalities"},
    "monterrey": {"name": "Monterrey", "state": 19, "iso": "MX-NLE", "munis": [6, 9, 10, 12, 18, 19, 21, 25, 26, 31, 39, 41, 45, 46, 48, 49],
                  "centre": [25.6866, -100.3161], "level": "municipio", "label": "Municipalities", "unit": "municipality", "pop_label": "Municipal",
                  "osm": "osm_monterrey_municipios.json",
                  "boundary": "The Monterrey Metropolitan Area (Zona Metropolitana de Monterrey, as delimited in Metrópolis de México 2020), mapped by its 16 municipalities"},
    # names: the municipalities as OpenStreetMap names them, for metropolitan areas listed by name rather than code
    # held: INEGI's records for these municipalities jump from about 10 deaths a year (2015 to 2018) to 54 (2019) and 164
    # (2022), and Toluca's own accidents treble in 2023, so the series isn't yet usable
    "toluca": {"hold": True, "name": "Toluca", "state": 15, "iso": "MX-MEX", "munis": None, "centre": [19.2826, -99.6557], "level": "municipio",
               "label": "Municipalities", "unit": "municipality", "pop_label": "Municipal", "osm": "osm_edomex_municipios.json",
               "names": ["Toluca", "Almoloya de Juárez", "Calimaya", "Chapultepec", "Lerma", "Metepec", "Mexicaltzingo", "Ocoyoacac",
                         "Otzolotepec", "Rayón", "San Antonio la Isla", "San Mateo Atenco", "Temoaya", "Tenango del Valle", "Xonacatlán",
                         "Zinacantepec"],
               "boundary": "The Toluca Metropolitan Area (Zona Metropolitana de Toluca, as delimited in Metrópolis de México 2020), mapped by its 16 municipalities"},
}


def plain(name: str) -> str:
    """A municipality name without accents or case, for matching OpenStreetMap's names."""
    return "".join(c for c in unicodedata.normalize("NFD", name) if unicodedata.category(c) != "Mn").lower().strip()
PARTS = {"COND": "driver", "PASA": "passenger", "PEAT": "Pedestrian", "CICL": "Cyclist", "OTRO": "Other", "NE": "Other"}


def accidents() -> pd.DataFrame:
    """The accidents in STATES from every year's file, cut once to Parquet; the national zip is deleted."""
    cut = RAW / "atus_cut.parquet"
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
                d = d[pd.to_numeric(d["ID_ENTIDAD"], errors="coerce").isin(STATES)]
                parts.append(d)
                print(f"  {n}: {len(d):,} accidents in the {len(STATES)} states")
        pd.concat(parts, ignore_index=True).to_parquet(cut, index=False)
        z.unlink()
    return pd.read_parquet(cut)


def people(a: pd.DataFrame) -> pd.DataFrame:
    """One row per accident and road user, with deaths and injuries. Drivers and passengers in an accident with a
    motorcycle count as motorcyclists, and the others as car occupants (ATUS doesn't say which vehicle each was in)."""
    a = a.copy()
    a["state"] = pd.to_numeric(a["ID_ENTIDAD"], errors="coerce")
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
        rows.append(pd.DataFrame({"state": a["state"], "year": a["year"], "mun": a["mun"], "road_user": u, "fatal": dead, "slight": hurt}))
    p = pd.concat(rows, ignore_index=True)
    return p[(p.fatal + p.slight) > 0].dropna(subset=["year", "mun"])


def areas(cfg: dict) -> gpd.GeoDataFrame:
    q = (f'[out:json][timeout:180];area["ISO3166-2"="{cfg["iso"]}"]["boundary"="administrative"]->.a;'
         'relation(area.a)["boundary"="administrative"]["admin_level"="6"];out geom;')
    rows = []
    for e in overpass(q, RAW / cfg["osm"]).get("elements", []):
        t = e.get("tags", {})
        code = str(t.get("ref:INEGI") or t.get("INEGI:MUNID") or t.get("ref") or "")
        if e.get("type") != "relation" or not re.fullmatch(f"{cfg['state']:02d}\\d{{3}}", code):
            continue
        if cfg["munis"] and int(code[2:]) not in cfg["munis"]:
            continue
        if cfg.get("names") and plain(t.get("name", "")) not in {plain(n) for n in cfg["names"]}:
            continue
        shell, hole = _rings(e.get("members", []), "outer"), _rings(e.get("members", []), "inner")
        rows.append({"id": str(int(code[2:])), "name": t.get("name"),
                     "geometry": shell.difference(hole) if hole is not None and not hole.is_empty else shell})
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326).to_crs(CRS)
    g["geometry"] = g.geometry.buffer(0)
    return g


def population(state: int) -> dict[str, int]:
    with zipfile.ZipFile(fetch(ITER.format(state=state), RAW / f"iter_{state:02d}_cpv2020_csv.zip")) as f:
        n = next(x for x in f.namelist() if "conjunto_de_datos_iter" in x.lower())
        d = pd.read_csv(io.BytesIO(f.read(n)), encoding="utf-8-sig", low_memory=False)
    d.columns = [c.upper() for c in d.columns]
    tot = d[(pd.to_numeric(d["MUN"], errors="coerce") > 0) & (pd.to_numeric(d["LOC"], errors="coerce") == 0)]
    return {str(int(r.MUN)): int(r.POBTOT) for r in tot.itertuples()}


def build(slug: str) -> None:
    cfg = CITIES[slug]
    _, _, web = dirs(slug)
    RAW.mkdir(parents=True, exist_ok=True)
    g = areas(cfg)
    if cfg.get("names"):
        assert len(g) == len(cfg["names"]), f"OpenStreetMap matched {len(g)} of {len(cfg['names'])}: {sorted(g['name'])}"
        cfg = {**cfg, "munis": sorted(int(i) for i in g["id"])}
    a = accidents()
    st, mu, yr = (pd.to_numeric(a[c], errors="coerce") for c in ("ID_ENTIDAD", "ID_MUNICIPIO", "ANIO"))
    mine = (st == cfg["state"]) & (mu.isin(cfg["munis"]) if cfg["munis"] else mu.between(1, 999))
    recorded = yr[mine].value_counts().to_dict()  # accidents recorded each year
    p = people(a[mine])
    start = cfg.get("start", START)
    early = {int(y): int(v) for y, v in p[p.year.between(START, start - 1)].groupby("year").fatal.sum().items()}
    years = sorted(int(y) for y in p.year.unique() if y >= start)
    p = p[p.year.isin(years)]
    pop = {k: v for k, v in population(cfg["state"]).items() if k in set(g["id"])}
    ids = sorted(g["id"], key=int)
    by = p.groupby(["mun", "year", "road_user"])[SEVS].sum()
    cells = {}
    for k in ids:
        c = []
        for y in years:
            for u in USERS:
                for s in SEVS:
                    key = (int(k), y, u)
                    c.append(float(by.at[key, s]) if key in by.index else 0.0)
        cells[k] = {"pop": [pop.get(k, 0)], "c": c}
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2020, "when": "2020 Census (INEGI)"}],
        "traffic": [], "levels": [{"key": cfg["level"], "label": cfg["label"], "file": "areas.geojson", "roads": {}, "areas": cells}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=15)
    tot = p.groupby(["year", "road_user"])[SEVS].sum().reset_index()
    total = sum(pop.values())
    write_json(web / "summary.json", summarize(slug, tot, years, USERS, total, 2020, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, total, len(g), recorded, p.groupby("year").fatal.sum().to_dict(), early), pretty=True)
    dead = p.groupby("year").fatal.sum().astype(int).to_dict()
    print(f"{cfg['name']}: {years[0]} to {years[-1]}; killed at the scene by year {dead}; by road user "
          f"{p.groupby('road_user').fatal.sum().astype(int).to_dict()}; residents {total:,}; areas {len(g)}")
    report(web)


def meta(slug, cfg, years, pop, n_areas, recorded, dead, early) -> dict:
    jump = recorded.get(2022, 0) > 1.4 * recorded.get(2021, 1)
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "Mexico", "country_code": "MX",
        "centre": cfg["centre"], "counts": "people",
        "boundary": {"description": cfg["boundary"],
                     "source": "OpenStreetMap's administrative boundaries (admin level 6, with INEGI codes)", "url": "https://www.openstreetmap.org/copyright"},
        "population": {"value": pop, "year": 2020, "source": f"INEGI, 2020 Census of Population and Housing (ITER): residents by {cfg['unit']}",
                       "url": ITER_PAGE, "when": "15 March 2020"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Killed at the scene of the accident (INEGI's urban accident statistics don't count later deaths in hospital)",
            "fatal_days": None, "fatal_rule": "scene",
            "slight": "Injured: everyone hurt but not killed at the scene (the statistics don't separate serious injuries)",
            "reported": "Road accidents in urban and suburban areas recorded by the authorities and compiled by INEGI (ATUS)",
        },
        "severity_map": {"fatal": "*MUERTO (drivers, passengers, pedestrians, cyclists, others)", "slight": "*HERIDO"},
        "user_map": {"Pedestrian": "PEATMUERTO, PEATHERIDO", "Cyclist": "CICLMUERTO, CICLHERIDO",
                     "Motorcyclist": "drivers and passengers in accidents involving a motorcycle",
                     "Car occupant": "drivers and passengers in every other accident (cars, buses, trucks and the rest)",
                     "Other": "other and unspecified people (OTRO, NE)", "Bus passenger": "not separated"},
        "comparable": {"ksi": None},
        "levels": [{"key": cfg["level"], "label": cfg["label"], "count": n_areas, "boundary": f"{cfg['boundary']} (OpenStreetMap, INEGI codes)"}],
        "match": f"INEGI's own {cfg['unit']} for each accident",
        "sources": [
            {"name": "INEGI, Accidentes de tránsito terrestre en zonas urbanas y suburbanas (ATUS), open data", "url": ATUS_PAGE, "licence": "INEGI terms of free use (Términos de libre uso)"},
            {"name": f"INEGI, Censo de Población y Vivienda 2020, ITER (state {cfg['state']:02d})", "url": ITER_PAGE, "licence": "INEGI terms of free use"},
            {"name": "OpenStreetMap, administrative boundaries via the Overpass API", "url": "https://www.openstreetmap.org/copyright", "licence": "Open Database License 1.0"},
        ],
        "attribution": "INEGI (ATUS; Censo de Población y Vivienda 2020) and © OpenStreetMap contributors.",
        "caveats": [
            f"INEGI counts people killed at the scene, not those who die later in hospital, so {cfg['name']}'s deaths are fewer than they would be on the 30-day count most cities here use, and its rate isn't directly comparable.",
            "The statistics count people killed and injured as drivers, passengers, pedestrians, cyclists and others, but not which vehicle each driver or passenger was in: those in accidents involving a motorcycle count as motorcyclists, and the rest as car occupants.",
            *([f"INEGI's files record {recorded[2022]:,} accidents in {cfg['name']} in 2022 against {recorded[2021]:,} in 2021, more likely from wider reporting than from more crashes; deaths at the scene went from {int(dead.get(2021, 0))} to {int(dead.get(2022, 0))}."] if jump else []),
            *([f"INEGI's files for {', '.join(str(y) for y in early)} record far fewer deaths at the scene in the area ({', '.join(str(v) for v in early.values())}) than later years, so the map starts in {years[0]}."] if early else []),
            f"{cfg['pop_label']} populations are the 2020 Census residents, used for every year.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    for slug in sys.argv[1:] or [k for k, c in CITIES.items() if not c.get("hold")]:
        build(slug)
