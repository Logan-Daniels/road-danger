"""French cities from the national injury-accident files (BAAC, ONISR), 2019 onwards, by arrondissement.

Every injury accident reported to the police in France, with each person's injury (killed within 30 days, in hospital
for more than 24 hours, slightly injured) and vehicle. The format changed in 2019, so earlier years are left out.
Boundaries and populations come from geo.api.gouv.fr (IGN and INSEE).

    .venv/bin/python -m pipeline.cities.france paris lyon marseille
"""
from __future__ import annotations

import re
import sys

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA, fetch, get_json
from ..common.geo import points_in_areas
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

DATASET = "https://www.data.gouv.fr/api/1/datasets/53698f4ca3a729239d2036df/"
GEO = "https://geo.api.gouv.fr/communes"
YEARS = list(range(2019, 2026))  # 2025's files published 30 October 2026
CITIES = {
    "paris": {"name": "Paris", "dep": "75", "commune": "75056", "prefix": "751", "centre": [48.8566, 2.3522], "n": 20},
    "lyon": {"name": "Lyon", "dep": "69", "commune": "69123", "prefix": "6938", "centre": [45.7640, 4.8357], "n": 9},
    "marseille": {"name": "Marseille", "dep": "13", "commune": "13055", "prefix": "132", "centre": [43.2965, 5.3698], "n": 16},
}
KINDS = {"car": r"^car", "usagers": r"^usagers", "vehicules": r"^vehicules?[-_]\d{4}"}
BIKE, MOTO, CAR, BUS = {"01", "80"}, {"02", "30", "31", "32", "33", "34", "35", "36", "41", "42", "43"}, {"03", "07", "10"}, {"37", "38"}


def national() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Accidents and the people in them, for the three cities' departments, as lean Parquet (the CSVs are deleted)."""
    raw, interim, _ = dirs("fr", web=False)
    acc_pq, ppl_pq = interim / "baac_accidents.parquet", interim / "baac_people.parquet"
    if not acc_pq.exists():
        res = get_json(DATASET)["resources"]
        deps = {c["dep"] for c in CITIES.values()}
        accs, ppl = [], []
        for y in YEARS:
            f = {}
            for kind, pat in KINDS.items():
                r = next(x for x in res if re.search(pat, x["title"], re.I) and str(y) in x["title"] and "immatricul" not in x["title"].lower())
                f[kind] = fetch(r["url"], raw / f"{kind}-{y}.csv")
            read = lambda p: pd.read_csv(p, sep=";", dtype=str, encoding="utf-8", encoding_errors="replace").rename(columns=lambda c: c.strip()).rename(columns={"Accident_Id": "Num_Acc"})  # 2025's vehicle file has a line break inside its header
            a = read(f["car"])
            a = a[a["dep"].isin(deps)][["Num_Acc", "dep", "com", "lat", "long"]].assign(year=y)
            u = read(f["usagers"])[["Num_Acc", "id_vehicule", "catu", "grav"]]
            v = read(f["vehicules"])[["Num_Acc", "id_vehicule", "catv"]]
            u = u[u["Num_Acc"].isin(set(a["Num_Acc"]))].merge(v, on=["Num_Acc", "id_vehicule"], how="left")
            accs.append(a)
            ppl.append(u)
            for p in f.values():
                p.unlink()
        pd.concat(accs).to_parquet(acc_pq, index=False)
        pd.concat(ppl).to_parquet(ppl_pq, index=False)
    return pd.read_parquet(acc_pq), pd.read_parquet(ppl_pq)


def road_user(people: pd.DataFrame) -> pd.Series:
    catu, catv = people["catu"].str.strip(), people["catv"].fillna("").str.strip().str.zfill(2)
    out = pd.Series("Other", index=people.index)
    occ = catu.isin(["1", "2"])
    out[occ & catv.isin(CAR)] = "Car occupant"
    out[occ & catv.isin(BUS)] = "Bus passenger"
    out[occ & catv.isin(MOTO)] = "Motorcyclist"
    out[occ & catv.isin(BIKE)] = "Cyclist"
    out[catu == "3"] = "Pedestrian"
    return out


FLUX = "https://www.insee.fr/fr/statistiques/fichier/8582949/base-flux-mobilite-domicile-lieu-travail-2022_csv.zip"
FLUX_PAGE = "https://www.insee.fr/fr/statistiques/8582949"


COUNTERS = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets"
NEAR = 20  # metres: an accident this close to a counted arc counts as on it


def paris_traffic(arr: gpd.GeoDataFrame) -> tuple[pd.Series, gpd.GeoDataFrame, str]:
    """Million vehicle-km a year on the arcs of Paris's permanent traffic counters (the City's comptages routiers
    permanents: mean hourly flow over the 13 months the portal keeps, times 24 x 365 x the arc's length), by
    arrondissement; the counted arcs; and the period the means cover. Arcs are one direction each."""
    raw = ROOT / "data" / "raw" / "paris"
    raw.mkdir(parents=True, exist_ok=True)
    mf, gf = raw / "arcs_mean_flow.csv", raw / "arcs.geojson"
    if not mf.exists():
        r = requests.get(f"{COUNTERS}/comptages-routiers-permanents/exports/csv", headers=UA, timeout=900, params={
            "select": "iu_ac, avg(q) as q, count(q) as n, min(t_1h) as first, max(t_1h) as last", "group_by": "iu_ac", "delimiter": ";"})
        r.raise_for_status()
        mf.write_bytes(r.content)
    if not gf.exists():
        r = requests.get(f"{COUNTERS}/referentiel-comptages-routiers/exports/geojson", headers=UA, timeout=900)
        r.raise_for_status()
        gf.write_bytes(r.content)
    f = pd.read_csv(mf, sep=";", dtype={"iu_ac": str})
    f = f[(f.iu_ac != "*") & (pd.to_numeric(f.n, errors="coerce") >= 24 * 30)]  # at least a month of hours
    period = f"{str(f['first'].min())[:7]} to {str(f['last'].max())[:7]}"
    arcs = gpd.read_file(gf).to_crs(2154)
    arcs["iu_ac"] = arcs["iu_ac"].astype(str)
    arcs = arcs.merge(f[["iu_ac", "q"]], on="iu_ac", how="inner")
    arcs["daily"] = pd.to_numeric(arcs.q, errors="coerce").fillna(0) * 24
    arcs = arcs[arcs.daily > 0]
    pieces = gpd.overlay(arcs[["daily", "geometry"]], arr[["id", "geometry"]], how="intersection", keep_geom_type=True)
    return (pieces.daily * pieces.length / 1000 * 365 / 1e6).groupby(pieces["id"]).sum(), arcs, period


def commuting() -> tuple[pd.Series, pd.Series]:
    """People leaving each commune or arrondissement to work elsewhere, and people arriving from elsewhere to work there,
    from INSEE's 2022 census home-to-work flows (employed people aged 15 and over; Paris, Lyon and Marseille by arrondissement)."""
    import io
    import zipfile
    f = ROOT / "data" / "raw" / "france" / "flux_domicile_travail_2022.zip"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(FLUX, headers={"User-Agent": "Mozilla/5.0"}, timeout=600)
        r.raise_for_status()
        f.write_bytes(r.content)
    z = zipfile.ZipFile(f)
    d = pd.read_csv(z.open(next(n for n in z.namelist() if n.endswith(".csv"))), sep=";", dtype={"CODGEO": str, "DCLT": str},
                    usecols=["CODGEO", "DCLT", "NBFLUX_C22_ACTOCC15P"])
    d = d[d.CODGEO != d.DCLT]
    return d.groupby("CODGEO").NBFLUX_C22_ACTOCC15P.sum(), d.groupby("DCLT").NBFLUX_C22_ACTOCC15P.sum()


def build(slug: str) -> None:
    cfg = CITIES[slug]
    raw, _, web = dirs(slug)
    f = raw / "arrondissements.geojson"
    if not f.exists():
        import json
        listed = get_json(GEO, {"type": "arrondissement-municipal", "codeDepartement": cfg["dep"], "fields": "nom,code,population"})
        feats = [get_json(f"{GEO}/{a['code']}", {"type": "arrondissement-municipal", "fields": "nom,code,population,contour",
                                                 "format": "geojson", "geometry": "contour"})
                 for a in listed if a["code"].startswith(cfg["prefix"])]
        f.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    arr = gpd.read_file(f).to_crs(2154)
    arr = arr[arr["code"].str.startswith(cfg["prefix"])].rename(columns={"code": "id", "nom": "name"})
    acc, ppl = national()
    acc = acc[acc["dep"] == cfg["dep"]].copy()
    acc["lat"] = pd.to_numeric(acc["lat"].str.replace(",", "."), errors="coerce")
    acc["lon"] = pd.to_numeric(acc["long"].str.replace(",", "."), errors="coerce")
    acc, outside = points_in_areas(acc.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, arr, ["id"], 100)
    p = ppl.merge(acc[["Num_Acc", "id", "year"]], on="Num_Acc", how="inner")
    g = p["grav"].str.strip()
    p["fatal"], p["serious"], p["slight"] = ((g == "2").astype(float), (g == "3").astype(float), (g == "4").astype(float))
    p = p[p[["fatal", "serious", "slight"]].sum(axis=1) > 0].copy()
    p["road_user"] = road_user(p)
    codes = list(arr["id"])
    counts = flat_counts(p, "id", codes, YEARS, USERS, SEVERITIES)
    pop = arr.set_index("id")["population"]
    out, inn = commuting()
    wd = (pop - out.reindex(pop.index).fillna(0) + inn.reindex(pop.index).fillna(0)).clip(lower=0)
    print(f"{cfg['name']}: workday population {int(wd.sum()):,} against {int(pop.sum()):,} residents")
    traffic, roads, extra, note = [], {}, {k: {} for k in codes}, None
    if slug == "paris":
        mvkm, arcs, period = paris_traffic(arr)
        pts = gpd.GeoDataFrame(acc[["Num_Acc"]].copy(), geometry=gpd.points_from_xy(acc.lon, acc.lat), crs=4326).to_crs(2154)
        near = gpd.sjoin_nearest(pts, arcs[["geometry"]], how="left", max_distance=NEAR, distance_col="d")
        on_ids = set(near.loc[near.d.notna(), "Num_Acc"])
        counted = flat_counts(p[p["Num_Acc"].isin(on_ids)], "id", codes, YEARS, USERS, SEVERITIES)
        traffic, roads = [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100}], {"t": "counted"}
        extra = {k: {"m": counted[k], "t": [round(float(mvkm.get(k, 0)), 2)] * len(YEARS)} for k in codes}
        note = (f"Traffic is the mean flow on the {len(arcs):,} road arcs of the City of Paris's permanent counters, {period} (the 13 months its open "
                f"data portal keeps), held at that level for every year; Paris's traffic has fallen since 2019, so earlier years' rates per vehicle-km "
                f"are overstated. The traffic view counts only casualties within {NEAR} m of a counted arc.")
        print(f"Paris: {len(arcs):,} counted arcs, {arcs.length.sum() / 1000:,.0f} km, {mvkm.sum():,.0f} million vehicle-km a year ({period}); "
              f"{len(on_ids):,} of {len(acc):,} accidents within {NEAR} m")
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": YEARS, "users": USERS, "severities": SEVERITIES, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": None, "when": "latest INSEE legal population"},
                       {"key": "wd", "label": "Workday population", "per": 10_000, "year": 2022, "when": "INSEE 2022 census home-to-work flows"}],
        "traffic": traffic,
        **({"counted_roads": "roads with the City of Paris's permanent traffic counters (its main roads and the Boulevard Périphérique)"} if traffic else {}),
        "levels": [{"key": "arrondissements", "label": "Arrondissements", "file": "areas.geojson", "roads": roads,
                    "areas": {k: {"pop": [int(pop.get(k, 0)), int(round(wd.get(k, 0)))], "c": counts[k], **extra[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    arr["name"] = arr["name"].str.replace(f"{cfg['name']} ", "", regex=False).str.replace(" Arrondissement", "", regex=False)
    write_areas(arr, web / "areas.geojson", "id", "name", tolerance=10)
    city = get_json(GEO, {"code": cfg["commune"], "fields": "nom,population"})[0]
    write_json(web / "summary.json", summarize(slug, p, YEARS, USERS, int(city["population"]), None, ksi=True), pretty=True)
    m = meta(slug, cfg, int(city["population"]), len(codes))
    if note:
        m["caveats"][-1] = note
        m["sources"].append({"name": "Ville de Paris, Comptage routier : données trafic issues des capteurs permanents, and its référentiel géographique",
                             "url": "https://opendata.paris.fr/explore/dataset/comptages-routiers-permanents/", "licence": "Open Database License (ODbL)"})
    write_json(web / "meta.json", m, pretty=True)
    print(f"{cfg['name']}: {len(acc):,} accidents in {len(codes)} arrondissements ({outside:,} in the department but outside); "
          f"killed {int(p['fatal'].sum())}, hospitalised {int(p['serious'].sum())}, slightly injured {int(p['slight'].sum())}; "
          f"users {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; population {int(city['population']):,}")
    report(web)


def meta(slug: str, cfg: dict, pop: int, n: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "France", "country_code": "FR", "nation": None,
        "centre": cfg["centre"],
        "boundary": {"description": f"The commune of {cfg['name']}, made up of its {cfg['n']} arrondissements",
                     "source": "geo.api.gouv.fr (IGN boundaries, INSEE codes)", "url": "https://geo.api.gouv.fr/"},
        "population": {"value": pop, "year": None, "source": "INSEE, latest legal population of the commune, via geo.api.gouv.fr",
                       "url": "https://geo.api.gouv.fr/"},
        "years": [YEARS[0], YEARS[-1]],
        "definitions": {
            "fatal": "Killed: died within 30 days of the accident", "fatal_days": 30,
            "serious": "In hospital for more than 24 hours (a French definition, unlike Britain's serious injury)",
            "slight": "Slightly injured: treated, but in hospital for no more than 24 hours",
            "reported": "Injury accidents on public roads reported to the police or gendarmerie (BAAC, ONISR)",
        },
        "severity_map": {"fatal": "grav 2 (tué)", "serious": "grav 3 (blessé hospitalisé)", "slight": "grav 4 (blessé léger)"},
        "user_map": {"Pedestrian": "catu 3", "Cyclist": "occupants of bicycles and e-bikes (catv 01, 80)",
                     "Motorcyclist": "occupants of mopeds, scooters, motorcycles, quads and three-wheelers",
                     "Car occupant": "occupants of cars, light quadricycles and vans (catv 03, 07, 10)",
                     "Bus passenger": "occupants of buses and coaches (catv 37, 38)",
                     "Other": "occupants of goods vehicles, trams, e-scooters and everything else"},
        "comparable": {"ksi": None},
        "levels": [{"key": "arrondissements", "label": "Arrondissements", "count": n, "boundary": "Municipal arrondissements"}],
        "match": "Accidents placed in the arrondissement their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": f"ONISR, Bases de données annuelles des accidents corporels de la circulation routière (BAAC), {YEARS[0]} to {YEARS[-1]}",
             "url": "https://www.data.gouv.fr/datasets/53698f4ca3a729239d2036df/", "licence": "Licence Ouverte / Open Licence (Etalab)"},
            {"name": "geo.api.gouv.fr: commune and arrondissement boundaries and populations", "url": "https://geo.api.gouv.fr/",
             "licence": "Licence Ouverte / Open Licence (Etalab)"},
            {"name": "INSEE, Mobilités professionnelles en 2022 : déplacements domicile - lieu de travail (base flux de mobilité)", "url": FLUX_PAGE,
             "licence": "Licence Ouverte / Open Licence (Etalab)"},
        ],
        "attribution": "Source: Observatoire national interministériel de la sécurité routière (BAAC), data.gouv.fr; IGN and INSEE via geo.api.gouv.fr. Licence Ouverte.",
        "caveats": [
            "France's national files changed format in 2019, so the map starts in 2019.",
            "A serious injury in France means more than 24 hours in hospital, so serious injuries aren't compared with other countries.",
            "Workday population is residents, minus those who work in another arrondissement or commune, plus those who come in to work, from INSEE's 2022 census home-to-work flows (employed people aged 15 and over).",
            "There are no citywide traffic counts on the same basis, so the map has residents and workday population only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
