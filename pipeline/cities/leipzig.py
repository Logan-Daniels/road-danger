"""Leipzig from the statistical offices' accident atlas (Unfallatlas), by its 63 Ortsteile and 10 Stadtbezirke, with
residents and yearly totals from the City of Leipzig's statistics office (Amt für Statistik und Wahlen).

As for the other German cities, the map counts accidents, each by its worst injury and given to its most vulnerable
party. The totals count people: the city's yearly figures for people killed and seriously and slightly injured, shared
out by road user in the atlas's proportions (as for Berlin, Hamburg and Cologne). Saxony's statistics office's table
46241-003Z (its guest download gives the latest year only) is a cross-check.

    .venv/bin/python -m pipeline.cities.leipzig
"""
from __future__ import annotations

import csv
import io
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
from .cologne import totals
from .munich import fetch

SLUG, CRS, START, LAST = "leipzig", 25833, 2016, 2025
AGS = "14713000"  # ULAND 14, statistical region 7 (Leipzig), Kreis 13
STAT = "https://statistik.leipzig.de/opendata/api"
UNF = f"{STAT}/values?kategorie_nr=10&rubrik_nr=3&periode=y&format=csv"
EWR = f"{STAT}/kdvalues?kategorie_nr=2&rubrik_nr=1&periode=y&format=csv"
GEODATA = ("https://static.leipzig.de/fileadmin/mediendatenbank/leipzig-de/Stadt/02.1_Dez1_Allgemeine_Verwaltung/"
           "12_Statistik_und_Wahlen/Geodaten")
SAXONY = ("https://www.statistik.sachsen.de/genonline/online?sequenz=tabelleDownload&selectionname=46241-003Z"
          "&regionalschluessel={}&format=csv")


def atlas(raw, name: str, land: str, regbez: str, kreis: str, start: int, last: int) -> pd.DataFrame:
    """The atlas's accidents in one Kreis, cut once from the yearly national files."""
    path = raw / name
    if not path.exists():
        frames = []
        for y in range(start, last + 1):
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
            d = d[(d["ULAND"].str.strip().str.lstrip("0") == land) & (d["UREGBEZ"].str.strip() == regbez)
                  & (d["UKREIS"].str.strip().str.lstrip("0") == kreis)]
            print(f"  atlas {y}: {len(d):,} accidents", flush=True)
            frames.append(d)
        pd.concat(frames).to_csv(path, index=False)
    return frame(pd.read_csv(path, dtype=str), start, last)


def official(raw) -> dict[int, dict[str, int]]:
    """People killed, seriously injured and slightly injured each year, from the city's statistics office."""
    rows = list(csv.reader(fetch(UNF, raw / "verkehrsunfaelle.csv").read_text(encoding="utf-8-sig").splitlines()))
    head, keys, out = rows[0], {"Getötete Personen": "fatal", "Schwerverletzte": "serious", "Leichtverletzte": "slight"}, {}
    for r in rows[1:]:
        if len(r) > 4 and r[3].strip() == "mit Personenschaden" and r[4].strip() in keys:
            for j, y in enumerate(head):
                if y.isdigit() and START <= int(y) <= LAST and j < len(r):
                    v = r[j].strip()
                    out.setdefault(int(y), {})[keys[r[4].strip()]] = int(v) if v.isdigit() else 0
    return {y: v for y, v in out.items() if len(v) == 3}


def residents(raw) -> tuple[dict[str, int], int, str]:
    """Residents (main home) by Ortsteil and Stadtbezirk at the end of the latest year, from the city's register."""
    rows = list(csv.reader(fetch(EWR, raw / "einwohner_ortsteile.csv").read_text(encoding="utf-8-sig").splitlines()))
    head = rows[0]
    year = max(h for h in head if h.isdigit())
    j = head.index(year)
    pop = {r[0].strip(): int(r[j]) for r in rows[1:]
           if len(r) > j and r[1].strip() == "Einwohner insgesamt" and r[j].strip().isdigit()}
    return pop, pop["Stadt Leipzig"], year


def saxony(raw) -> tuple[int, int, int, int] | None:
    """Saxony's statistics office's latest year for the city: (year, killed, seriously injured, slightly injured)."""
    try:
        f = fetch(SAXONY.format(AGS), raw / "saxony_46241-003Z.csv", {"User-Agent": "Mozilla/5.0"})  # the Safari agent gets an empty reply
        for line in f.read_text(encoding="latin-1").splitlines():
            p = line.split(";")
            if len(p) >= 10 and p[0].strip() == AGS:
                n = lambda v: int(v) if v.strip().isdigit() else 0
                return int(p[2]), n(p[7]), n(p[8]), n(p[9])
    except Exception as e:
        print("  Saxony cross-check unavailable:", e)
    return None


def areas(raw) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    ot = gpd.read_file(fetch(f"{GEODATA}/Ortsteile_Leipzig_UTM33N.json", raw / "ortsteile.json"))
    sb = gpd.read_file(fetch(f"{GEODATA}/Stadtbezirke_Leipzig_UTM33N.json", raw / "stadtbezirke.json"))
    out = []
    for g in (ot, sb):
        if g.crs is None:
            g = g.set_crs(CRS)
        g = g.to_crs(CRS)
        g["name"] = g["Name"].astype(str).str.strip()
        g["geometry"] = g.geometry.buffer(0)
        out.append(g)
    ot, sb = out
    ot["id"] = ot["OT"].astype(str).str.strip().str.zfill(2)
    ot["parent"] = ot["id"].str[0]  # an Ortsteil's first digit is its Stadtbezirk
    sb["id"] = sb["SBZ"].astype(str).str.strip()
    return ot, sb


def build() -> None:
    raw, _, web = dirs(SLUG)
    ot, sb = areas(raw)
    pop, total, pop_year = residents(raw)
    for g in (ot, sb):
        g["resident"] = g["name"].map(pop)
    missing = list(ot.loc[ot.resident.isna(), "name"]) + list(sb.loc[sb.resident.isna(), "name"])
    for g in (ot, sb):
        g["resident"] = g["resident"].fillna(0).astype(int)
    a = atlas(raw, "unfallorte_leipzig.csv", "14", "7", "13", START, LAST)
    off = official(raw)
    years = [y for y in range(START, LAST + 1) if y in off and (a.year == y).any()]
    a = a[a.year.isin(years)]
    p, outside = points_in_areas(a.dropna(subset=["lat", "lon"]), "lon", "lat", 4326, ot, ["id"], 100)
    p["bez"] = p["id"].map(ot.set_index("id")["parent"])
    levels = []
    for key, label, file, g, col in (("ortsteile", "Ortsteile", "areas.geojson", ot, "id"),
                                     ("stadtbezirke", "Stadtbezirke", "stadtbezirke.geojson", sb, "bez")):
        ids = sorted(g["id"], key=int)
        counts = flat_counts(p, col, ids, years, USERS, SEVERITIES)
        res = g.set_index("id")["resident"]
        levels.append({"key": key, "label": label, "file": file, "roads": {},
                       "areas": {k: {"pop": [int(res.get(k, 0))], "c": counts[k]} for k in ids}})
    data = {
        "schema": SCHEMA_VERSION, "slug": SLUG, "years": years, "users": USERS, "severities": SEVERITIES, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": int(pop_year),
                        "when": f"residents with their main home in Leipzig, 31 December {pop_year}"}],
        "traffic": [], "levels": levels, "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(ot, web / "areas.geojson", "id", "name", parent_col="parent", tolerance=10)
    write_areas(sb, web / "stadtbezirke.geojson", "id", "name", tolerance=15)
    tot = totals(off, a, years)
    write_json(web / "summary.json", summarize(SLUG, tot, years, USERS, total, int(pop_year), ksi=True), pretty=True)
    state = saxony(raw)
    write_json(web / "meta.json", meta(years, len(ot), len(sb), total, pop_year, off, state), pretty=True)
    print(f"Leipzig: {len(a):,} injury accidents {years[0]} to {years[-1]}, {len(p):,} placed in {len(ot)} Ortsteile ({outside:,} outside); "
          f"fatal accidents {int(a.fatal.sum())}; official killed { {y: off[y]['fatal'] for y in years} }; seriously injured "
          f"{ {y: off[y]['serious'] for y in years} }; slightly { {y: off[y]['slight'] for y in years} }; residents {total:,} ({pop_year}), "
          f"areas sum {int(ot.resident.sum()):,}; no population for {missing}; Saxony's office {state}")
    report(web)


def meta(years, n, nb, pop, pop_year, off, state) -> dict:
    cav = [
        "The map counts accidents, each by its worst injury, not people: an accident that killed one person and seriously injured two counts once, as fatal.",
        "The atlas records who was involved, not who was hurt, so each accident goes to its most vulnerable party: pedestrian, then cyclist, motorcyclist, other road users (such as e-scooters, buses and trams), then car. The city's totals by road user share its yearly counts of people out in the atlas's proportions.",
        f"Residents are the city's register of people with their main home in Leipzig at 31 December {pop_year}, for the map and the headline rate alike.",
        "There are no citywide traffic counts on the same basis, so the map has residents only.",
    ]
    if state and state[0] in off:
        y, f, s, l = state
        o = off[y]
        cav.insert(2, f"The totals are the city statistics office's; for {y}, it counted {o['fatal']} deaths, {o['serious']:,} serious and {o['slight']:,} slight "
                      f"injuries, and Saxony's statistics office {f}, {s:,} and {l:,}.")
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "Leipzig", "country": "Germany", "country_code": "DE", "nation": "Saxony",
        "centre": [51.3397, 12.3731], "counts": "collisions",
        "boundary": {"description": f"The City of Leipzig, mapped by its {n} Ortsteile and {nb} Stadtbezirke",
                     "source": "Stadt Leipzig, Amt für Statistik und Wahlen: Geodaten der Ortsteile and der Stadtbezirke", "url": "https://opendata.leipzig.de/"},
        "population": {"value": pop, "year": int(pop_year),
                       "source": f"Stadt Leipzig, Amt für Statistik und Wahlen: residents with their main home in Leipzig, 31 December {pop_year} (the city's register)",
                       "url": EWR, "when": f"31 December {pop_year}"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured: admitted to hospital for at least 24 hours", "slight": "Slightly injured: all other injuries",
            "reported": "Accidents with personal injury recorded by the police",
            "map": "The map counts accidents, each by its worst injury; the city's totals count people",
        },
        "severity_map": {"fatal": "UKATEGORIE 1 (map); Getötete Personen (totals)", "serious": "UKATEGORIE 2 (map); Schwerverletzte (totals)",
                         "slight": "UKATEGORIE 3 (map); Leichtverletzte (totals)"},
        "user_map": {"Pedestrian": "accidents involving a pedestrian", "Cyclist": "involving a cyclist (and no pedestrian)",
                     "Motorcyclist": "involving a motorcycle or moped", "Other": "other road users, such as e-scooters, buses and trams",
                     "Car occupant": "involving cars and goods vehicles only"},
        "comparable": {"ksi": None},
        "levels": [{"key": "ortsteile", "label": "Ortsteile", "count": n, "boundary": f"Leipzig's {n} Ortsteile"},
                   {"key": "stadtbezirke", "label": "Stadtbezirke", "count": nb, "boundary": f"Leipzig's {nb} Stadtbezirke"}],
        "match": "Accidents placed in the Ortsteil their coordinates fall in (within 100 m of an edge)",
        "sources": [
            {"name": "Statistische Ämter des Bundes und der Länder, Unfallatlas (accident locations)", "url": "https://unfallatlas.statistikportal.de/",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Stadt Leipzig, Amt für Statistik und Wahlen: Verkehrsunfälle (yearly) and Einwohner by Ortsteil (yearly)", "url": UNF,
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Stadt Leipzig, Geodaten der Ortsteile and der Stadtbezirke (GeoJSON)", "url": f"{GEODATA}/Ortsteile_Leipzig_UTM33N.json",
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
            {"name": "Statistisches Landesamt des Freistaates Sachsen, table 46241-003Z (cross-check)", "url": SAXONY.format(AGS),
             "licence": "Datenlizenz Deutschland – Namensnennung – Version 2.0"},
        ],
        "attribution": "Statistische Ämter des Bundes und der Länder (Unfallatlas) and Stadt Leipzig, Amt für Statistik und Wahlen.",
        "caveats": cav,
    }


if __name__ == "__main__":
    build()
