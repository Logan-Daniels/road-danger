"""Munich from the statistical offices' accident atlas (Unfallatlas), by the city's 25 Stadtbezirke, with residents
from the City of Munich's open data and official totals from the Bavarian statistics office (LfStat).

As for Berlin and Hamburg, the map counts accidents, each by its worst injury and given to its most vulnerable party.
The city's totals come from LfStat's annual reports "Straßenverkehrsunfälle in Bayern" (H1100D, table 18, column
München (KFS)), which give people killed and injured by the vehicle they were using, every year. They don't split off
the seriously injured, so: the 2024 monthly reports (H1101C, table 3) give the seriously injured share of everyone hurt;
that share of the annual injured gives 2024's seriously injured; and the atlas's serious accidents, scaled to that,
give the other years'.

    .venv/bin/python -m pipeline.cities.munich
"""
from __future__ import annotations

import io
import re
import warnings
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .berlin import ATLAS, frame

SLUG, CRS, START, LAST = "munich", 25832, 2018, 2024
LFSTAT = "https://www.statistik.bayern.de/mam/produkte/veroffentlichungen/statistische_berichte"
BEZIRKE = ("https://geoportal.muenchen.de/geoserver/gsm_wfs/ows?service=WFS&version=1.0.0&request=GetFeature"
           "&typeName=gsm_wfs:vablock_stadtbezirk&outputFormat=application/json")
POP = ("https://opendata.muenchen.de/dataset/e3f5dbd2-39cc-40cd-bc91-4bb49a0b1802/resource/a641ce6a-4e01-4f4b-9976-1ae6a47e3762"
       "/download/bevolkerung_bezirke_neu.csv")
POPULATION = (1_505_005, 2024)  # LfStat's official population at 31 December 2024 (Census 2022 basis)
POP_URL = "https://stadt.muenchen.de/dam/jcr:f81dbae2-43c0-4e14-8634-f012eba0e7d1/jaz_2024_regionaldaten.pdf"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
MODES = [("Kraftr", "Motorcyclist"), ("Personenkraftwagen", "Car occupant"), ("Güterkraft", "Other"), ("Fahrr", "Cyclist"),
         ("Fußgänger", "Pedestrian"), ("Übrige", "Other")]


def fetch(url: str, path, headers=BROWSER):
    if not path.exists():
        r = requests.get(url, headers=headers, timeout=600)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def annual(raw, year: int) -> dict:
    """People killed and injured in München (KFS) by the vehicle they used, from LfStat's annual report for a year."""
    import openpyxl
    warnings.filterwarnings("ignore")
    wb = openpyxl.load_workbook(fetch(f"{LFSTAT}/h1100d_{year}00.xlsx", raw / f"h1100d_{year}.xlsx"), read_only=True, data_only=True)
    for name in wb.sheetnames:
        rows = [list(r) for r in wb[name].iter_rows(values_only=True)]
        col = next((j for r in rows[:12] for j, c in enumerate(r)
                    if isinstance(c, str) and re.search(r"M[üu]n-?\s*chen\s*\(KFS\)", c.replace("\n", " ").replace("- ", "-"))), None)
        if col is None:
            continue
        out, block = {"killed": {}, "injured": {}}, None
        for r in rows:
            lab = " ".join(c for c in r[:2] if isinstance(c, str)).strip()
            if lab.startswith("Getötete Benutzer"):
                block = "killed"
                continue
            if lab.startswith("Verletzte Benutzer"):
                block = "injured"
                continue
            if block:
                user = next((u for key, u in MODES if lab.startswith(key)), None)
                if user is None:
                    if lab:
                        block = None
                    continue
                v = r[col] if col < len(r) else None
                n = int(v) if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit()) else 0
                out[block][user] = out[block].get(user, 0) + n
                if lab.startswith("Übrige"):
                    block = None
        if out["killed"] and out["injured"]:
            return out
    raise RuntimeError(f"no München column in the {year} annual report")


def serious_share_2024(raw) -> float:
    """Seriously injured as a share of everyone injured in München in 2024's monthly reports (table 3, by Kreis)."""
    ser = inj = 0
    for m in range(1, 13):
        x = pd.ExcelFile(fetch(f"{LFSTAT}/h1101c_2024{m:02d}.xlsx", raw / f"h1101c_2024{m:02d}.xlsx"))
        for s in x.sheet_names:
            d = x.parse(s, header=None)
            hit = None
            for _, r in d.iterrows():
                vals = [v for v in r.tolist() if not (isinstance(v, float) and pd.isna(v))]
                if vals and isinstance(vals[0], str) and vals[0].strip().startswith("München, Landeshauptstadt"):
                    hit = [0 if str(v).strip() in ("-", "") else int(v) for v in vals[1:8]]
                    break
            if hit:
                ser += hit[5]
                inj += hit[5] + hit[6]
                break
    return ser / inj


def accidents(raw) -> pd.DataFrame:
    path = raw / "unfallorte_munich.csv"
    if not path.exists():
        frames = []
        for y in range(START, LAST + 1):
            r = requests.get(ATLAS.format(y=y), headers=UA, timeout=600)
            r.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(r.content))
            member = max((i for i in z.infolist() if i.filename.lower().endswith((".csv", ".txt"))), key=lambda i: i.file_size)
            data = z.read(member.filename)
            try:
                d = pd.read_csv(io.BytesIO(data), sep=";", dtype=str, encoding="utf-8-sig")
            except UnicodeDecodeError:
                d = pd.read_csv(io.BytesIO(data), sep=";", dtype=str, encoding="latin-1")
            d.columns = [c.strip() for c in d.columns]
            frames.append(d[(d["ULAND"].str.strip().str.lstrip("0") == "9") & (d["UREGBEZ"].str.strip() == "1")
                            & (d["UKREIS"].str.strip().str.lstrip("0") == "62")])
        pd.concat(frames).to_csv(path, index=False)
    return frame(pd.read_csv(path, dtype=str), START, LAST)


def areas(raw) -> gpd.GeoDataFrame:
    g = gpd.read_file(fetch(BEZIRKE, raw / "vablock_stadtbezirk.geojson"))
    if g.crs is None:
        g = g.set_crs(CRS)
    g["id"] = g["sb_nummer"].astype(int).astype(str)
    g = g.dissolve(by="id", aggfunc="first").reset_index().to_crs(CRS)
    pop = pd.read_csv(fetch(POP, raw / "bev_bezirke_2024.csv", UA), encoding="utf-8-sig")
    pop.columns = [c.strip().lower() for c in pop.columns]
    pop = pop[pd.to_numeric(pop["stadtbezirksnummer"], errors="coerce").notna()]
    pop["id"] = pop["stadtbezirksnummer"].astype(int).astype(str)
    g = g.merge(pop[["id", "stadtbezirk", "bevölkerung"]], on="id", how="left")
    num = g["bevölkerung"].map(lambda v: re.sub(r"\D", "", str(v)) if pd.notna(v) else "")  # some counts have spaces between thousands
    g["name"], g["resident"] = g["stadtbezirk"].fillna(g["sb_name"]), pd.to_numeric(num, errors="coerce").fillna(0)
    return g


def build() -> None:
    raw, _, web = dirs(SLUG)
    z = areas(raw)
    codes = list(z["id"])
    res = z.set_index("id")["resident"]
    a = accidents(raw)
    years = list(range(START, LAST + 1))
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, z, ["id"], 100)
    counts = flat_counts(p, "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2024, "when": "residents with their main home in Munich, 31 December 2024"}],
        "traffic": [],
        "levels": [{"key": "bezirke", "label": "Stadtbezirke", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", tolerance=10)
    off = {y: annual(raw, y) for y in years}
    share = serious_share_2024(raw)
    sh = a.groupby(["year", "road_user"])[["fatal", "serious", "slight"]].sum()
    scale = share * sum(off[2024]["injured"].values()) / sh.loc[2024, "serious"].sum()
    rows = []
    for y in years:
        part = sh.loc[y].reindex(USERS).fillna(0)
        serious = part["serious"].sum() * scale
        for u in USERS:
            s_u = serious * part.at[u, "serious"] / max(part["serious"].sum(), 1)
            injured_u = off[y]["injured"].get(u, 0)
            rows.append({"year": y, "road_user": u, "fatal": off[y]["killed"].get(u, 0), "serious": min(s_u, injured_u) if injured_u else s_u,
                         "slight": max(injured_u - s_u, 0)})
    tot = pd.DataFrame(rows)
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, POPULATION[0], POPULATION[1], ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, len(codes), int(res.sum()), share, scale), pretty=True)
    print(f"Munich: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(codes)} Stadtbezirke ({outside:,} outside); "
          f"fatal accidents {int(a.fatal.sum())}; official deaths {int(tot.fatal.sum())} "
          f"{ {y: sum(off[y]['killed'].values()) for y in years} }; serious share {share:.3f}, scale {scale:.3f}; residents {int(res.sum()):,}")
    report(web)


def meta(years: list[int], n: int, registered: int, share: float, scale: float) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Munich", "country": "Germany", "country_code": "DE", "nation": "Bavaria",
        "centre": [48.1372, 11.5756], "counts": "collisions",
        "boundary": {"description": "The City of Munich (Landeshauptstadt München), mapped by its 25 Stadtbezirke",
                     "source": "Landeshauptstadt München, GeoPortal: Stadtbezirke", "url": "https://geoportal.muenchen.de/"},
        "population": {"value": POPULATION[0], "year": POPULATION[1],
                       "source": "Bayerisches Landesamt für Statistik, official population at 31 December 2024 (Census 2022 basis); the map's "
                                 f"Stadtbezirke use the city's register of residents with their main home there ({registered:,} in all)",
                       "url": POP_URL, "when": "31 December 2024"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete (totals)", "serious": "UKATEGORIE 2 (map); seriously injured, estimated (totals)",
                         "slight": "UKATEGORIE 3 (map); Verletzte minus seriously injured (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian; in the totals, pedestrians killed or hurt",
                     "Cyclist": "involving a cyclist (and no pedestrian); in the totals, people on bicycles and pedelecs",
                     "Motorcyclist": "involving a motorcycle or moped; in the totals, people on motorcycles and mopeds",
                     "Other": "other road users, such as e-scooters, buses and trams; in the totals, goods vehicles and others",
                     "Car occupant": "involving cars and goods vehicles only; in the totals, people in cars"},
        "comparable": {"ksi": None},
        "levels": [{"key": "bezirke", "label": "Stadtbezirke", "count": n, "boundary": "Munich's 25 Stadtbezirke"}],
        "match": "Accidents placed in the Stadtbezirk their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Bayerisches Landesamt für Statistik, Straßenverkehrsunfälle in Bayern (H1100D annual reports 2018 to 2024; H1101C monthly reports 2024)",
             "url": "https://www.statistik.bayern.de/statistik/wirtschaft_handel/verkehr/index.html", "licence": "Creative Commons Attribution 4.0"},
            {"name": "Landeshauptstadt München, Bevölkerung in den Stadtbezirken am 31.12.2024", "url": "https://opendata.muenchen.de/dataset/bevoelkerung-stadtbezirken",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Landeshauptstadt München, GeoPortal: Stadtbezirke (WFS)", "url": "https://geoportal.muenchen.de/", "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas), Bayerisches Landesamt für Statistik and Landeshauptstadt München.",
        "caveats": [
            "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
            "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's deaths by road user are the statistical office's own counts by vehicle.",
            f"The statistical office's annual tables don't split off the seriously injured, so they're estimated: {share * 100:.1f}% of people hurt in 2024's monthly reports were seriously injured, and other years scale the atlas's serious accidents to match.",
            "The city's register of residents (used for the map's Stadtbezirke) runs about 7% above the official population, which uses the 2022 Census.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    build()
