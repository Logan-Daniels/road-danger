"""Bogotá from the Secretaría Distrital de Movilidad's crash database (SIGAT): one row per person killed or injured in
a crash the traffic police reported, 2010 to 2025, by UPZ and by localidad, with DANE's population projections.

The city's open data portal and the SDM's own map server time out from outside Colombia, so the records come from
ArcGIS Hub's download service, which exports the SDM's live Siniestralidad_BD layers: people killed (layer 0), people
injured (layer 1) and vehicles (table 5, for the vehicle each driver or passenger was in).

Deaths count within 30 days: deaths recorded more than 30 days after the crash count as injuries. Injuries aren't
graded, so there's no serious category (as for Japan) and Bogotá isn't compared on KSI.

From 2008 to 2020 the database holds every record twice, once under a report number starting A and once under one
starting AA, whose copy codes cyclists and motorcyclists as drivers. Only the A copies are used; they match the
city's published totals.

    .venv/bin/python -m pipeline.cities.bogota
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import fetch as download
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

SLUG, START, LAST, POP_YEAR = "bogota", 2010, 2025, 2024
CRS = 9377  # MAGNA-SIRGAS / Origen-Nacional, in metres
ITEM = "ea243e7de8e846c8bd27e47c08771d66"  # SDM, Siniestralidad_BD (sig.simur.gov.co, Accidentalidad/AccidentalidadAnalisis)
HUB = "https://hub.arcgis.com/api/v3/datasets/" + ITEM + "_{}/downloads/data?format=csv&spatialRefId=4326&where=1%3D1"
ITEM_PAGE = "https://www.arcgis.com/home/item.html?id=" + ITEM
DANE = ("https://www.dane.gov.co/files/censo2018/proyecciones-de-poblacion/Bogota/"
        "anexo-proyecciones-poblacion-bogota-desagreacion-loc-2018-2035-UPZ-2018-2024.xlsx")
DANE_PAGE = ("https://www.dane.gov.co/index.php/estadisticas-por-tema/demografia-y-poblacion/proyecciones-de-poblacion/"
             "proyecciones-de-poblacion-bogota")
BOUNDS = "https://services2.arcgis.com/EK0CumERYSQlzENC/arcgis/rest/services/{}/FeatureServer/0/query"
UPZ_PAGE = "https://www.arcgis.com/home/item.html?id=0578d646f3fa4b01ba184caab47a3c06"
CAR = {"AUTOMOVIL", "CAMIONETA", "CAMPERO"}
BUS = {"BUS", "BUSETA", "MICROBUS"}
SMALL = {"de", "del", "la", "las", "los", "el", "y"}
SEVS = ["fatal", "slight"]  # no serious category, so the map offers killed and injured only
FIX = {"19": "Ciudad Bolívar"}  # DANE's table spells it without the accent


def plain(s) -> str:
    """Upper case without accents, for matching names."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().upper()


def title(s) -> str:
    words = str(s).strip().lower().split()
    return " ".join(w if (i and w in SMALL) else w[:1].upper() + w[1:] for i, w in enumerate(words))


def boundaries(raw) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """UPZs (the urban planning zones; the layer's plain-numbered rural planning units are left out) and localidades."""
    out = []
    for name, file in (("UPZ_Bogotá", "upz.geojson"), ("LOCALIDAD_Bogotá", "localidades.geojson")):
        f = raw / file
        if not f.exists():
            r = requests.get(BOUNDS.format(quote(name)), params={"where": "1=1", "outFields": "*", "outSR": 4326, "f": "geojson"},
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=300)
            r.raise_for_status()
            f.write_bytes(r.content)
        out.append(gpd.read_file(f).set_crs(4326, allow_override=True).to_crs(CRS))
    upz, loc = out
    upz = upz[upz["COD_UPZ"].astype(str).str.upper().str.startswith("UPZ")].copy()
    upz["id"] = upz["COD_UPZ"].astype(str).str.extract(r"(\d+)")[0].astype(int).astype(str)
    upz["loc"] = pd.to_numeric(upz["COD_LOCALI"], errors="coerce").astype("Int64").astype(str)
    upz = upz.dissolve(by="id", aggfunc={"NOMBRE_UPZ": "first", "loc": "first"}).reset_index()
    upz["name"] = upz["NOMBRE_UPZ"].map(title)
    loc["id"] = pd.to_numeric(loc["COD_LOCALI"], errors="coerce").astype(int).astype(str)
    loc = loc.dissolve(by="id", aggfunc={"LOCALIDAD": "first"}).reset_index()
    for g in (upz, loc):
        g["geometry"] = g.geometry.buffer(0)
    return upz, loc


def population(raw) -> tuple[dict, dict, dict]:
    """DANE's projections for mid-2024: residents by localidad (urban and rural), by UPZ, and the localidades' names."""
    x = download(DANE, raw / "dane_proyecciones_loc_upz.xlsx")
    l = pd.read_excel(x, sheet_name="Localidades", header=11, dtype={"COD_LOC": str})
    l = l[(l["AÑO"] == POP_YEAR) & ~l["AREA"].astype(str).str.strip().str.lower().str.startswith("total")]  # urban plus rural rows
    key = pd.to_numeric(l["COD_LOC"], errors="coerce").astype(int).astype(str)
    loc = l.groupby(key)["TOTAL"].sum().round().astype(int).to_dict()
    names = l.groupby(key)["NOM_LOC"].first().to_dict()
    u = pd.read_excel(x, sheet_name="UPZ Bogota 2018_2024", header=7, dtype={"UPZ": str, "LOC": str})
    u = u[u["AÑO"] == POP_YEAR]
    upz = u.groupby(pd.to_numeric(u["UPZ"], errors="coerce").astype(int).astype(str))["Total"].sum().round().astype(int).to_dict()
    return loc, {k: FIX.get(k, v) for k, v in names.items()}, upz


def vehicles(raw, forms: set) -> pd.DataFrame:
    """Each vehicle's class, for the reports used. The full table has number plates, so only the class is kept."""
    lean = raw / "vehicles.parquet"
    if not lean.exists():
        f = download(HUB.format(5), raw / "vehiculo.csv")
        v = pd.read_csv(f, encoding="utf-8-sig", usecols=["FORMULARIO", "CODIGO_VEHICULO", "CLASE"], dtype=str)
        v = v[v["FORMULARIO"].isin(forms)].copy()
        v["veh"] = v["CODIGO_VEHICULO"].fillna("").str.replace(r"\.0$", "", regex=True).str.strip()
        v[["FORMULARIO", "veh", "CLASE"]].drop_duplicates(["FORMULARIO", "veh"]).to_parquet(lean, index=False)
        f.unlink()
    return pd.read_parquet(lean)


def people(raw) -> pd.DataFrame:
    """Everyone killed or injured from START to LAST, one row each (A copies only), with their vehicle's class."""
    lean = raw / "victims.parquet"
    if not lean.exists():
        cols = ["X", "Y", "FORMULARIO", "FECHA_OCURRENCIA_ACC", "ANO_OCURRENCIA_ACC", "LOCALIDAD", "CODIGO_VEHICULO", "CONDICION_A"]
        parts = []
        for file, layer, extra, sev in (("muerto.csv", 0, ["MUERTE_POSTERIOR", "FECHA_POSTERIOR_MUERTE"], "fatal"),
                                        ("lesionado.csv", 1, [], "slight")):
            d = pd.read_csv(download(HUB.format(layer), raw / file), encoding="utf-8-sig", usecols=cols + extra, dtype=str)
            d["sev"] = sev
            parts.append(d)
        p = pd.concat(parts, ignore_index=True)
        p["year"] = pd.to_numeric(p["ANO_OCURRENCIA_ACC"], errors="coerce")
        p = p[p["FORMULARIO"].fillna("").str.match(r"A\d") & p["year"].between(START, LAST)].copy()
        p["veh"] = p["CODIGO_VEHICULO"].fillna("").str.replace(r"\.0$", "", regex=True).str.strip()
        p = p.merge(vehicles(raw, set(p["FORMULARIO"])), how="left", on=["FORMULARIO", "veh"])
        p.drop(columns=["ANO_OCURRENCIA_ACC", "CODIGO_VEHICULO"]).to_parquet(lean, index=False)
        for file in ("muerto.csv", "lesionado.csv"):
            (raw / file).unlink(missing_ok=True)
    return pd.read_parquet(lean)


def casualties(p: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Severity within 30 days, road user from the person's condition and vehicle, and where the crash was."""
    t = pd.to_datetime(p["FECHA_OCURRENCIA_ACC"].str[:10], format="%Y/%m/%d", errors="coerce")
    later = pd.to_datetime(p["FECHA_POSTERIOR_MUERTE"].str[:10], format="%Y/%m/%d", errors="coerce")
    late = ((p["sev"] == "fatal") & ((later - t).dt.days > 30)).to_numpy()
    sev = np.where(late, "slight", p["sev"].to_numpy())
    cond = p["CONDICION_A"].fillna("").str.strip().str.upper()
    cls = p["CLASE"].fillna("").str.strip().str.upper()
    user = np.select(
        [cond == "PEATON", (cond == "CICLISTA") | (cls == "BICICLETA"),
         (cond == "MOTOCICLISTA") | cls.isin({"MOTOCICLETA", "MOTOCICLO"}), cls.isin(CAR), cls.isin(BUS)],
        ["Pedestrian", "Cyclist", "Motorcyclist", "Car occupant", "Bus passenger"], "Other")
    c = pd.DataFrame({"year": p["year"].astype(int).to_numpy(), "road_user": user,
                      "lon": pd.to_numeric(p["X"], errors="coerce").to_numpy(), "lat": pd.to_numeric(p["Y"], errors="coerce").to_numpy(),
                      "loc_name": p["LOCALIDAD"].map(plain).to_numpy()})
    for s in SEVERITIES:
        c[s] = (sev == s).astype(int)
    return c, int(late.sum())


def place(c: pd.DataFrame, areas: gpd.GeoDataFrame) -> pd.Series:
    """The area each casualty's crash is in, by its coordinates (within 50 m of an edge)."""
    ok = c["lon"].between(-74.6, -73.9) & c["lat"].between(3.7, 4.9)
    pts = gpd.GeoDataFrame(index=c.index[ok], geometry=gpd.points_from_xy(c.loc[ok, "lon"], c.loc[ok, "lat"]), crs=4326).to_crs(CRS)
    hit = gpd.sjoin_nearest(pts, areas[["id", "geometry"]], how="left", max_distance=50)
    hit = hit[~hit.index.duplicated()]
    return hit["id"].reindex(c.index)


def build() -> None:
    raw, _, web = dirs(SLUG)
    upz, loc = boundaries(raw)
    loc_pop, loc_names, upz_pop = population(raw)
    loc["name"] = loc["id"].map(loc_names)
    c, late = casualties(people(raw))
    c["upz"] = place(c, upz)
    by_name = {plain(n): i for i, n in zip(loc["id"], loc["LOCALIDAD"])}
    c["loc"] = place(c, loc).fillna(c["loc_name"].map(by_name))
    years = list(range(START, LAST + 1))
    levels, placed = [], {}
    for key, label, file, g, pops in (("upz", "Planning zones (UPZ)", "areas.geojson", upz, upz_pop),
                                      ("localidades", "Localidades", "localidades.geojson", loc, loc_pop)):
        col = "upz" if key == "upz" else "loc"
        codes = sorted(g["id"], key=int)
        here = c[c[col].isin(codes)]
        placed[key] = len(here)
        counts = flat_counts(here, col, codes, years, USERS, SEVS)
        levels.append({"key": key, "label": label, "file": file, "roads": {},
                       "areas": {k: {"pop": [int(pops.get(k, 0))], "c": counts[k]} for k in codes}})
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": POP_YEAR, "when": "DANE projection for mid-2024"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(upz, web / "areas.geojson", "id", "name", parent_col="loc", tolerance=15)
    write_areas(loc, web / "localidades.geojson", "id", "name", tolerance=20)
    total = sum(loc_pop.values())
    write_json(web / "summary.json", summarize(SLUG, c, years, USERS, total, POP_YEAR, ksi=False), pretty=True)
    yearly = c.groupby("year")[["fatal", "slight"]].sum()
    no_pop = [k for k in upz["id"] if upz_pop.get(k, 0) == 0]
    write_json(web / "meta.json", meta(years, len(upz), len(loc), total, len(c), placed, late, yearly, no_pop), pretty=True)
    print(f"Bogotá: {len(c):,} people ({int(c.fatal.sum()):,} killed within 30 days, {int(c.slight.sum()):,} injured; "
          f"{late} later deaths counted as injuries); placed {placed['upz']:,} in {len(upz)} UPZs and {placed['localidades']:,} in "
          f"{len(loc)} localidades; deaths by user {c.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; by year "
          f"{yearly['fatal'].astype(int).to_dict()}; injured by year {yearly['slight'].astype(int).to_dict()}; population {total:,} "
          f"(UPZs {sum(upz_pop.values()):,}; UPZs without a projection {no_pop})")
    report(web)


def meta(years, n_upz, n_loc, pop, n, placed, late, yearly, no_pop) -> dict:
    inj0, inj1 = int(yearly.loc[START, "slight"]), int(yearly.loc[POP_YEAR, "slight"])
    d0, d1 = int(yearly.loc[START, "fatal"]), int(yearly.loc[POP_YEAR, "fatal"])
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Bogotá", "country": "Colombia", "country_code": "CO", "nation": None,
        "centre": [4.6486, -74.1080],
        "boundary": {"description": f"The Capital District of Bogotá, mapped by its {n_upz} UPZs (urban planning zones) and {n_loc} localidades",
                     "source": "IDECA's UPZ and localidad boundaries (as published on ArcGIS Online by the Secretaría de Cultura, Recreación y Deporte)",
                     "url": UPZ_PAGE},
        "population": {"value": pop, "year": POP_YEAR,
                       "source": "DANE and the Secretaría Distrital de Planeación, population projections by localidad (2018 Census basis)",
                       "url": DANE_PAGE, "when": "mid-2024 projection"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash", "fatal_days": 30,
            "serious": "Not available: Bogotá's crash records don't grade injuries",
            "slight": "Injured (every injured person, including people who died more than 30 days after the crash)",
            "reported": "Crashes reported by the traffic police (IPAT reports) and entered in the city's SIGAT database",
        },
        "severity_map": {"fatal": "MUERTO (killed), within 30 days", "serious": "none", "slight": "LESIONADO (injured)"},
        "user_map": {"Pedestrian": "CONDICION_A PEATON", "Cyclist": "CICLISTA (riders and passengers) or a bicycle",
                     "Motorcyclist": "MOTOCICLISTA (riders and passengers) or a motorcycle",
                     "Car occupant": "drivers and passengers of cars, SUVs and pick-ups (AUTOMOVIL, CAMPERO, CAMIONETA), taxis included",
                     "Bus passenger": "drivers and passengers of buses, busetas and microbuses, TransMilenio included",
                     "Other": "goods vehicles, tricycles, carts, machinery and unidentified vehicles"},
        "comparable": {"ksi": None},
        "levels": [{"key": "upz", "label": "Planning zones (UPZ)", "count": n_upz,
                    "boundary": f"Bogotá's {n_upz} UPZs; the rural land outside them appears only by localidad"},
                   {"key": "localidades", "label": "Localidades", "count": n_loc, "boundary": f"Bogotá's {n_loc} localidades"}],
        "match": (f"{placed['upz']:,} of {n:,} people placed in a UPZ and {placed['localidades']:,} in a localidad, by the crash's "
                  "coordinates (or, for localidades, the localidad the police recorded)"),
        "sources": [
            {"name": "Secretaría Distrital de Movilidad, Siniestralidad_BD (SIGAT): people killed, people injured and vehicles, via ArcGIS Hub",
             "url": ITEM_PAGE, "licence": "Creative Commons Attribution (the Secretaría Distrital de Movilidad's open data licence)"},
            {"name": "DANE and SDP, Proyecciones de población desagregadas por localidades 2018-2035 y UPZ 2018-2024", "url": DANE_PAGE,
             "licence": "Open, with attribution"},
            {"name": "IDECA, UPZ and localidad boundaries (Secretaría de Cultura, Recreación y Deporte's ArcGIS layers)", "url": UPZ_PAGE,
             "licence": "Open, with attribution"},
        ],
        "attribution": "Secretaría Distrital de Movilidad de Bogotá (SIGAT), DANE and IDECA.",
        "caveats": [
            f"Deaths count within 30 days of the crash: {late:,} people recorded as dying later than that, from {START} to {LAST}, count as injured instead.",
            "The city's records don't grade injuries, so every injured person counts as slightly hurt and Bogotá isn't compared on serious injuries.",
            f"Injuries are as the traffic police recorded them: {inj0:,} in {START} and {inj1:,} in {POP_YEAR}, while deaths went from {d0:,} to {d1:,}.",
            f"Residents are DANE's projections for mid-{POP_YEAR} from the 2018 Census, the latest by UPZ"
            + (f"; {len(no_pop)} UPZs have no projection, so they show no rate." if no_pop else "."),
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
