"""Finnish cities from Statistics Finland: the located road traffic accidents with personal injuries (the
tieliikenne WFS layers, one a year), mapped by postal code area with Paavo's residents, and the people killed,
seriously injured and injured in each municipality by road user from StatFin table 12z7.

    .venv/bin/python -m pipeline.cities.finland helsinki espoo vantaa tampere turku oulu
"""
from __future__ import annotations

import json
import sys

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common.fetch import UA, fetch
from ..common.geo import points_in_areas
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

RAW = ROOT / "data" / "raw" / "fi"
CRS, YEARS, MAP_SEVS = 3067, list(range(2015, 2025)), ["fatal", "slight"]
ACC = "https://geo.stat.fi/geoserver/tieliikenne/wfs"
PNO = "https://geo.stat.fi/geoserver/postialue/wfs"
PX = "https://pxdata.stat.fi/PxWeb/api/v1/en/StatFin/ton/12z7.px"
PX_PAGE = "https://stat.fi/en/statistics/ton"
ACC_PAGE = "https://www.stat.fi/en/statistics/ton"
PNO_PAGE = "https://pxdata.stat.fi/PxWeb/pxweb/en/Postinumeroalueittainen_avoin_tieto/"
CITIES = {
    "helsinki": {"name": "Helsinki", "kunta": "091", "centre": [60.1699, 24.9384]},
    "espoo": {"name": "Espoo", "kunta": "049", "centre": [60.2055, 24.6559]},
    "vantaa": {"name": "Vantaa", "kunta": "092", "centre": [60.2934, 25.0378]},
    "tampere": {"name": "Tampere", "kunta": "837", "centre": [61.4978, 23.7610]},
    "turku": {"name": "Turku", "kunta": "853", "centre": [60.4518, 22.2666]},
    "oulu": {"name": "Oulu", "kunta": "564", "centre": [65.0121, 25.4651]},
    "jyvaskyla": {"name": "Jyväskylä", "kunta": "179", "centre": [62.2426, 25.7473]},
    "kuopio": {"name": "Kuopio", "kunta": "297", "centre": [62.8924, 27.6770]},
    "lahti": {"name": "Lahti", "kunta": "398", "centre": [60.9827, 25.6612]},
}
# StatFin's road users, grouped like everywhere else on the page
PX_USERS = {"JK_SS": "Pedestrian", "PP_SS": "Cyclist", "SP_SS": "Cyclist", "PL_SS": "Other", "MO_SS": "Motorcyclist", "MP_SS": "Motorcyclist",
            "HA_SS": "Car occupant", "PA_SS": "Car occupant", "KA_SS": "Car occupant", "LA_SS": "Bus passenger", "MU_SS": "Other"}


def wfs(base: str, layer: str, dest, cql: str | None = None) -> gpd.GeoDataFrame:
    url = f"{base}?service=WFS&version=2.0.0&request=GetFeature&typeNames={layer}&outputFormat=application/json&srsName=EPSG:{CRS}"
    if cql:
        url += "&CQL_FILTER=" + requests.utils.quote(cql)
    g = gpd.read_file(fetch(url, dest))
    return g.set_crs(CRS, allow_override=True)


def accidents() -> gpd.GeoDataFrame:
    """Every year's located injury accidents in Finland (about 3,000 a year), cached as GeoJSON."""
    RAW.mkdir(parents=True, exist_ok=True)
    parts = [wfs(ACC, f"tieliikenne:tieliikenne_{y}", RAW / f"tieliikenne_{y}.geojson").assign(year=y) for y in YEARS]
    a = pd.concat(parts, ignore_index=True)
    a["fatal"], a["slight"] = (a.vakav.astype(str) == "1").astype(int), (a.vakav.astype(str) == "2").astype(int)
    n = lambda c: pd.to_numeric(a.get(c, 0), errors="coerce").fillna(0)  # noqa: E731
    a["road_user"] = "Other"
    a.loc[(n("lkmhapa") + n("lkmlaka")) > 0, "road_user"] = "Car occupant"
    a.loc[(n("lkmmo") + n("lkmmp")) > 0, "road_user"] = "Motorcyclist"
    a.loc[n("lkmpp") > 0, "road_user"] = "Cyclist"
    a.loc[n("lkmjk") > 0, "road_user"] = "Pedestrian"
    a["x"], a["y"] = a.geometry.x, a.geometry.y
    return a


def totals(kunta: str) -> pd.DataFrame:
    """People killed, seriously injured and injured by year and road user (StatFin 12z7), as rows the summary takes."""
    dest = RAW / f"12z7_{kunta}.json"
    if not dest.exists():
        q = {"query": [
            {"code": "alue_23_20260101", "selection": {"filter": "item", "values": [f"KU{kunta}"]}},
            {"code": "tieluokka_2_20200101", "selection": {"filter": "item", "values": ["SSS"]}},
            {"code": "onnettomuus_15_20200101", "selection": {"filter": "item", "values": ["SSS"]}},
            {"code": "tienkayttaja_2_20200101", "selection": {"filter": "item", "values": list(PX_USERS)}},
            {"code": "contentscode", "selection": {"filter": "item", "values": ["ton-kuol", "ton-louk", "ton-loukv"]}},
            {"code": "timeperiod_y", "selection": {"filter": "item", "values": [str(y) for y in YEARS]}},
        ], "response": {"format": "json"}}
        r = requests.post(PX, json=q, headers=UA, timeout=120)
        r.raise_for_status()
        dest.write_text(r.text)
    d = json.loads(dest.read_text())
    cols = [c["code"] for c in d["columns"]]
    rows = []
    for x in d["data"]:
        k = dict(zip([c for c in cols if c != "contentscode"], x["key"]))
        rows.append({"user": PX_USERS[k["tienkayttaja_2_20200101"]], "year": int(k["timeperiod_y"]),
                     **{code: float(v) if v not in (".", "..", "") else 0.0 for code, v in zip(["ton-kuol", "ton-louk", "ton-loukv"], x["values"])}})
    t = pd.DataFrame(rows).groupby(["year", "user"], as_index=False).sum()
    return pd.DataFrame({"year": t.year, "road_user": t.user, "fatal": t["ton-kuol"], "serious": t["ton-loukv"],
                         "slight": (t["ton-louk"] - t["ton-loukv"]).clip(lower=0)})


WORKDAY_ENTRY = {"key": "w", "label": "Workday population", "per": 10_000, "year": 2024, "when": "Paavo 2024: residents, minus employed residents, plus jobs"}
WORKDAY_CAVEAT = ("Workday population is residents, minus employed residents, plus the people who work in each postal code area, all from Paavo's "
                  "2024 edition (Statistics Finland's employment statistics, by place of residence and place of work).")


def workday(g) -> pd.Series:
    """Residents, minus employed residents (pt_tyoll), plus the jobs located in the area (tp_tyopy), from the same Paavo file."""
    num = lambda c: pd.to_numeric(g[c], errors="coerce").clip(lower=0).fillna(0)
    return (num("he_vakiy") - num("pt_tyoll") + num("tp_tyopy")).clip(lower=0).round().astype(int)


def build(slug: str, a: gpd.GeoDataFrame) -> None:
    cfg = CITIES[slug]
    _, _, web = dirs(slug)
    g = wfs(PNO, "postialue:pno_tilasto_2024", RAW / f"pno_2024_{cfg['kunta']}.geojson", f"kunta='{cfg['kunta']}'")
    g["id"], g["name"] = g.postinumeroalue.astype(str), g.postinumeroalue.astype(str) + " " + g.nimi
    g["resident"] = pd.to_numeric(g.he_vakiy, errors="coerce").clip(lower=0).fillna(0).astype(int)
    pts, outside = points_in_areas(pd.DataFrame(a.drop(columns=["geometry", "id"], errors="ignore")), "x", "y", CRS, g[["id", "geometry"]], ["id"], 50)
    ids = sorted(g["id"])
    counts = flat_counts(pts, "id", ids, YEARS, USERS, MAP_SEVS)
    res = g.set_index("id")["resident"]
    wd = pd.Series(workday(g).values, index=g["id"])
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": YEARS, "users": USERS, "severities": MAP_SEVS, "values": None, "unit": "collisions",
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2024, "when": "Paavo 2024 (Statistics Finland)"}, WORKDAY_ENTRY],
        "traffic": [], "levels": [{"key": "postal", "label": "Postal code areas", "file": "areas.geojson", "roads": {},
                                   "areas": {k: {"pop": [int(res.get(k, 0)), int(wd.get(k, 0))], "c": counts[k]} for k in ids}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=15)
    tot = totals(cfg["kunta"])
    total = int(res.sum())
    write_json(web / "summary.json", summarize(slug, tot, YEARS, USERS, total, 2024, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, total, len(g), len(pts), tot), pretty=True)
    print(f"{cfg['name']}: {len(pts):,} injury accidents placed in {len(g)} postal areas; fatal accidents {int(pts.fatal.sum())}, people killed "
          f"{ {y: int(v) for y, v in tot.groupby('year').fatal.sum().items()} }; residents {total:,}")
    report(web)


def meta(slug, cfg, pop, n_areas, n, tot) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "Finland", "country_code": "FI",
        "centre": cfg["centre"], "counts": "collisions",
        "boundary": {"description": f"The municipality of {cfg['name']}, mapped by its postal code areas",
                     "source": "Statistics Finland, Paavo postal code areas 2024", "url": PNO_PAGE},
        "population": {"value": pop, "year": 2024, "source": "Statistics Finland, Paavo postal code area statistics, 2024 edition", "url": PNO_PAGE, "when": "Paavo 2024"},
        "years": [YEARS[0], YEARS[-1]],
        "definitions": {
            "fatal": "Killed: died within 30 days of the accident", "fatal_days": 30,
            "serious": "Seriously injured, as Statistics Finland counts them", "slight": "Other injuries",
            "reported": "Road traffic accidents with personal injuries known to the police (Statistics Finland's road traffic accident statistics)",
            "map": "The map counts injury accidents, each by its worst outcome; the totals count people",
        },
        "severity_map": {"fatal": "vakav 1 (map); ton-kuol (totals)", "serious": "ton-loukv (totals only)", "slight": "vakav 2 (map); ton-louk minus ton-loukv (totals)"},
        "user_map": {"Pedestrian": "pedestrians", "Cyclist": "bicycles and e-bikes", "Motorcyclist": "mopeds and motorcycles",
                     "Car occupant": "cars, vans and lorries", "Bus passenger": "buses", "Other": "light electric vehicles, such as e-scooters, and others"},
        "comparable": {"ksi": None},
        "levels": [{"key": "postal", "label": "Postal code areas", "count": n_areas, "boundary": "Paavo postal code areas 2024 (Statistics Finland)"}],
        "match": "Accidents placed in the postal code area their coordinates fall in (within 50 m of an edge)",
        "sources": [
            {"name": "Statistics Finland, road traffic accidents with personal injuries, located (WFS tieliikenne, 2015 to 2024)", "url": ACC_PAGE, "licence": "CC BY 4.0"},
            {"name": "Statistics Finland, StatFin table 12z7: personal injuries in road traffic accidents by area and road user", "url": PX_PAGE, "licence": "CC BY 4.0"},
            {"name": "Statistics Finland, Paavo: open data by postal code area, 2024", "url": PNO_PAGE, "licence": "CC BY 4.0"},
        ],
        "attribution": "Statistics Finland (CC BY 4.0).",
        "caveats": [
            "The map counts accidents, each by its worst outcome, and gives each to the most vulnerable party named in it: pedestrian, then cyclist, then moped or motorcycle rider, then car occupant. The totals and the road-user shares count people, from Statistics Finland's own table.",
            "Statistics Finland's located accidents leave out property-damage accidents, and the police learn of only some injury accidents, so injuries are undercounted; deaths are counted fully.",
            "Postal code area populations come from Paavo's 2024 edition, used for every year.",
            WORKDAY_CAVEAT,
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    acc = accidents()
    for s in sys.argv[1:] or list(CITIES):
        build(s, acc)
