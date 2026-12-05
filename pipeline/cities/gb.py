"""British cities from STATS19, one local authority each: 2011 wards, 2011 Census populations, DfT traffic and
road-by-road stretches. (London has its own builder, with the London Datastore's boundaries and boroughs.)

    .venv/bin/python -m pipeline.cities.gb birmingham manchester cardiff
"""
from __future__ import annotations

import io
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
import requests

from ..common import dft, gb_links, nomis, stats19
from ..common.export import flat_counts, report, write_areas, write_features, write_json, yearly
from ..common.exposure import aadf_to_mkm
from ..common.fetch import UA, fetch
from ..common.geo import points_in_areas
from ..common.schema import RAW, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize

CITIES = {
    "birmingham": {"name": "Birmingham", "lad": "E08000025", "nation": "England", "centre": [52.4796, -1.9026], "council": "Birmingham City Council"},
    "manchester": {"name": "Manchester", "lad": "E08000003", "nation": "England", "centre": [53.4794, -2.2453], "council": "Manchester City Council"},
    "cardiff": {"name": "Cardiff", "lad": "W06000015", "nation": "Wales", "centre": [51.4816, -3.1791], "council": "Cardiff Council"},
    "leeds": {"name": "Leeds", "lad": "E08000035", "nation": "England", "centre": [53.7997, -1.5492], "council": "Leeds City Council"},
    "liverpool": {"name": "Liverpool", "lad": "E08000012", "nation": "England", "centre": [53.4084, -2.9916], "council": "Liverpool City Council"},
    "sheffield": {"name": "Sheffield", "lad": "E08000019", "nation": "England", "centre": [53.3811, -1.4701], "council": "Sheffield City Council"},
    "bristol": {"name": "Bristol", "lad": "E06000023", "nation": "England", "centre": [51.4545, -2.5879], "council": "Bristol City Council"},
    "newcastle": {"name": "Newcastle upon Tyne", "lad": "E08000021", "nation": "England", "centre": [54.9783, -1.6178], "council": "Newcastle City Council"},
    "bradford": {"name": "Bradford", "lad": "E08000032", "nation": "England", "centre": [53.7960, -1.7594], "council": "City of Bradford Metropolitan District Council"},
    "leicester": {"name": "Leicester", "lad": "E06000016", "nation": "England", "centre": [52.6369, -1.1398], "council": "Leicester City Council"},
    "coventry": {"name": "Coventry", "lad": "E08000026", "nation": "England", "centre": [52.4068, -1.5197], "council": "Coventry City Council"},
    "nottingham": {"name": "Nottingham", "lad": "E06000018", "nation": "England", "centre": [52.9548, -1.1581], "council": "Nottingham City Council"},
    "brighton": {"name": "Brighton and Hove", "lad": "E06000043", "nation": "England", "centre": [50.8225, -0.1372], "council": "Brighton & Hove City Council"},
    "hull": {"name": "Hull", "lad": "E06000010", "nation": "England", "centre": [53.7676, -0.3274], "council": "Hull City Council"},
    "plymouth": {"name": "Plymouth", "lad": "E06000026", "nation": "England", "centre": [50.3755, -4.1427], "council": "Plymouth City Council"},
    "stoke": {"name": "Stoke-on-Trent", "lad": "E06000021", "nation": "England", "centre": [53.0027, -2.1794], "council": "Stoke-on-Trent City Council",
              "note": "The police records for Stoke-on-Trent hold far fewer injuries in 2021 to 2023 than in the years around them (2022 about a third of 2024's), which looks like a gap in reporting rather than safer roads, so injury rates for those years run low; its deaths look complete."},
    "wolverhampton": {"name": "Wolverhampton", "lad": "E08000031", "nation": "England", "centre": [52.5862, -2.1288], "council": "City of Wolverhampton Council"},
    "derby": {"name": "Derby", "lad": "E06000015", "nation": "England", "centre": [52.9225, -1.4746], "council": "Derby City Council"},
    "southampton": {"name": "Southampton", "lad": "E06000045", "nation": "England", "centre": [50.9097, -1.4044], "council": "Southampton City Council"},
    "swansea": {"name": "Swansea", "lad": "W06000011", "nation": "Wales", "centre": [51.6214, -3.9436], "council": "City and County of Swansea Council"},
    "sunderland": {"name": "Sunderland", "lad": "E08000024", "nation": "England", "centre": [54.9069, -1.3838], "council": "Sunderland City Council"},
    "salford": {"name": "Salford", "lad": "E08000006", "nation": "England", "centre": [53.4875, -2.2901], "council": "Salford City Council"},
    "york": {"name": "York", "lad": "E06000014", "nation": "England", "centre": [53.9600, -1.0873], "council": "City of York Council"},
    "miltonkeynes": {"name": "Milton Keynes", "lad": "E06000042", "nation": "England", "centre": [52.0406, -0.7594], "council": "Milton Keynes City Council"},
    "reading": {"name": "Reading", "lad": "E06000038", "nation": "England", "centre": [51.4543, -0.9781], "council": "Reading Borough Council"},
    "luton": {"name": "Luton", "lad": "E06000032", "nation": "England", "centre": [51.8787, -0.4200], "council": "Luton Borough Council"},
    # districts under a county council: the DfT files their count points under the county ("county"), so those inside the district are taken
    "oxford": {"name": "Oxford", "lad": "E07000178", "county": "E10000025", "nation": "England", "centre": [51.7520, -1.2577], "council": "Oxford City Council"},
    "cambridge": {"name": "Cambridge", "lad": "E07000008", "county": "E10000003", "nation": "England", "centre": [52.2053, 0.1218], "council": "Cambridge City Council"},
    "norwich": {"name": "Norwich", "lad": "E07000148", "county": "E10000020", "nation": "England", "centre": [52.6309, 1.2974], "council": "Norwich City Council"},
    "exeter": {"name": "Exeter", "lad": "E07000041", "county": "E10000008", "nation": "England", "centre": [50.7184, -3.5339], "council": "Exeter City Council"},
    # two-tier districts (Oxford, Cambridge, Norwich, Exeter) are left out: DfT's traffic counts are filed under their
    # county, so the builder finds no counted roads inside them
    "newport": {"name": "Newport", "lad": "W06000022", "nation": "Wales", "centre": [51.5842, -2.9977], "council": "Newport City Council"},
}
ONS = "https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services"
WARDS = f"{ONS}/Wards_December_2011_GCB_EW_2022/FeatureServer/0"
LADS = f"{ONS}/Local_Authority_Districts_December_2011_GB_BGC_2022/FeatureServer/0"
CENSUS_2011 = {"workday_population_2011.csv": ("WD102EW", "NM_151_1", "All usual residents", "population"),
               "resident_population_2011.csv": ("KS101EW", "NM_144_1", "All usual residents", "population"),
               "walk_to_work_2011.csv": ("QS701EW", "NM_568_1", "On foot", "walkers")}


def ons(layer: str, **params) -> gpd.GeoDataFrame:
    r = requests.get(layer + "/query", headers=UA, timeout=300,
                     params={"outFields": "*", "f": "geojson", "outSR": 4326, "where": "1=1", **params})
    r.raise_for_status()
    return gpd.read_file(io.BytesIO(r.content))


def wards(cfg: dict, raw) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    """The city's 2011 wards (those whose interior point lies inside its 2011 local authority boundary) and that boundary."""
    wf, lf = raw / "wards_2011.geojson", raw / "lad_2011.geojson"
    if not wf.exists():
        lad = ons(LADS, where=f"LAD11CD = '{cfg['lad']}'")
        x0, y0, x1, y1 = lad.total_bounds
        w = ons(WARDS, geometry=f"{x0},{y0},{x1},{y1}", geometryType="esriGeometryEnvelope", inSR=4326,
                spatialRel="esriSpatialRelIntersects", resultRecordCount=2000)
        inside = w.to_crs(27700).representative_point().within(lad.to_crs(27700).union_all())
        w[inside.values].to_file(wf, driver="GeoJSON")
        lad.to_file(lf, driver="GeoJSON")
    w = gpd.read_file(wf).to_crs(27700)
    cols = {c.upper(): c for c in w.columns}
    return w.rename(columns={cols["WD11CD"]: "id", cols["WD11NM"]: "name"}), gpd.read_file(lf).to_crs(27700)


def census_2011() -> dict[str, pd.Series]:
    """2011 Census workday and resident population and walking to work, for every ward in England and Wales."""
    raw, _, _ = dirs("gb", web=False)
    out = {}
    for name, (table, default, cell, value) in CENSUS_2011.items():
        fetch("", raw / name, mirror=RAW / "london" / name) if (RAW / "london" / name).exists() else None
        out[name.split("_")[0]] = nomis.table(table, default, cell, raw / name, value=value)
    return out


def population_2021(lad: str) -> int:
    """Usual residents in Census 2021 (table TS001) for one local authority, from Nomis."""
    r = requests.get(f"{nomis.NOMIS}/NM_2021_1.data.csv", headers=UA, timeout=120,
                     params={"geography": lad, "measures": "20100", "select": "geography_code,obs_value"})
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = [c.lower() for c in df.columns]
    if df.empty or (df["geography_code"] != lad).any():
        raise RuntimeError(f"Nomis TS001 gave no population for {lad}: {r.text[:200]}")
    return int(df["obs_value"].max())  # the total is the largest cell


def tiles(bounds) -> list[str]:
    """OS 100 km grid squares (such as SP) covering a bounding box in British National Grid metres."""
    letters = "ABCDEFGHJKLMNOPQRSTUVWXYZ"
    x0, y0, x1, y1 = (int(v // 100_000) for v in bounds)
    out = []
    for e in range(x0, x1 + 1):
        for n in range(y0, y1 + 1):
            l1 = (19 - n) - (19 - n) % 5 + (e + 10) // 5
            l2 = (19 - n) * 5 % 25 + e % 5
            out.append(letters[l1] + letters[l2])
    return out


def build(slug: str) -> None:
    cfg = CITIES[slug]
    raw, interim, web = dirs(slug)
    w, lad = wards(cfg, raw)
    x0, y0, x1, y1 = w.total_bounds
    col = stats19.collisions(columns=["collision_index", "collision_year", "location_easting_osgr", "location_northing_osgr",
                                      "first_road_class", "first_road_number"])
    col = col[col["location_easting_osgr"].between(x0 - 200, x1 + 200) & col["location_northing_osgr"].between(y0 - 200, y1 + 200)]
    col, outside = points_in_areas(col, "location_easting_osgr", "location_northing_osgr", 27700, w, ["id", "name"], 100)
    col = col.rename(columns={"collision_year": "year"})
    cas = stats19.with_severity(stats19.casualties(col["collision_index"]))
    cas = cas.merge(col[["collision_index", "id", "first_road_class"]], on="collision_index", how="inner")
    cas["counted"] = cas["first_road_class"].isin(stats19.MAJOR_ROAD_CLASSES)
    years = list(range(2010, int(cas["year"].max()) + 1))
    pop = census_2011()
    a = dft.aadf()
    a = a[(a["road_type"] == "Major") & a["year"].between(years[0], years[-1])]
    if cfg.get("county"):  # a district: its count points are filed under the county, so keep those inside the district
        a = a[a["local_authority_code"] == cfg["county"]]
        a = a[gpd.GeoSeries(gpd.points_from_xy(a["easting"], a["northing"]), crs=27700).within(w.union_all()).values].copy()
    else:
        a = a[a["local_authority_code"] == cfg["lad"]].copy()
    for src, k in (("all_motor_vehicles", "t"), ("pedal_cycles", "cy"), ("buses_and_coaches", "bu")):
        a[k] = aadf_to_mkm(a[src], a["link_length_km"])
    pts = gpd.GeoDataFrame(a, geometry=gpd.points_from_xy(a["easting"], a["northing"]), crs=27700)
    j = gpd.sjoin_nearest(pts, w[["id", "geometry"]], how="inner", max_distance=150)
    j = j[~j.index.duplicated()]
    tr = {k: j.pivot_table(index="id", columns="year", values=k, aggfunc="sum") for k in ("t", "cy", "bu")}
    codes = list(w["id"])
    c = flat_counts(cas, "id", codes, years, USERS, SEVERITIES)
    m = flat_counts(cas[cas["counted"]], "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES,
        "values": dft.casualty_values(),
        "population": [{"key": "w", "label": "Workday population", "per": 10_000, "year": 2011},
                       {"key": "r", "label": "Residents", "per": 10_000, "year": 2011},
                       {"key": "walk", "label": "Walking to work", "per": 1_000, "year": 2011, "user": "Pedestrian"}],
        "traffic": [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100},
                    {"key": "cy", "label": "Cycle traffic", "unit": "km cycled", "per": 10, "user": "Cyclist"},
                    {"key": "bu", "label": "Bus traffic", "unit": "bus-km", "per": 10, "user": "Bus passenger"}],
        "counted_roads": "major roads (motorways and A roads)",
        "levels": [{"key": "wards", "label": "Wards", "file": "areas.geojson", "roads": {"t": "counted", "cy": "counted", "bu": "counted"},
                    "areas": {k: {"pop": [int(pop["workday"].get(k, 0)), int(pop["resident"].get(k, 0)), int(pop["walk"].get(k, 0))],
                                  "c": c[k], "m": m[k], **{t: yearly(tr[t], k, years, 1 if t == "t" else 2) for t in tr}} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(w, web / "areas.geojson", "id", "name", tolerance=15)
    missing = [k for k in codes if not pop["workday"].get(k)]

    checks = road_by_road(slug, col, cas, a, w, years, web)

    resident = population_2021(cfg["lad"])
    write_json(web / "summary.json", summarize(slug, cas, years, USERS, resident, 2021, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, len(codes), resident), pretty=True)
    print(f"{cfg['name']}: {len(col):,} collisions in {len(codes)} wards ({outside:,} in the box but outside); "
          f"{len(cas):,} casualties, {years[0]} to {years[-1]}; wards without workday population: {missing}; "
          f"2021 residents {resident:,}; links {checks}")
    report(web)


def road_by_road(slug: str, col, cas, a, areas, years: list[int], web) -> dict:
    """Stretches around the city's DfT count points (gb_links), written as links.geojson and links_summary.json."""
    geo, checks = gb_links.build(col, cas, a, areas.union_all(), tiles(areas.total_bounds), years)
    out = geo.rename(columns={"count_point_id": "id", "road": "n", "local_authority_name": "p"})
    out["id"], out["geometry"] = out["id"].astype(str), out.geometry.simplify(5)
    write_features(out.to_crs(4326), web / "links.geojson", ["id", "n", "p", "km", "t", "x", "f", "s", "l"])
    y0p, y1p = years[-4], years[-1]
    p = gb_links.period_rates(geo, years, y0p, y1p).merge(geo[["count_point_id", "road", "km"]], on="count_point_id")
    p = p[p["years"] > 0]
    top = p.sort_values("ksi_rate_eb", ascending=False).head(10)
    write_json(web / "links_summary.json", {
        "schema": SCHEMA_VERSION, "slug": slug, "years": [y0p, y1p], "checks": checks,
        "pooled": {"ksi_per_100m_vkm": round(float((p["ksi"] * p["years"]).sum() / (p["mvkm"] * p["years"]).sum() * 100), 2),
                   "mvkm_a_year": round(float(p["mvkm"].sum()), 0), "stretches": int(len(p))},
        "top_ksi": [{"id": str(r.count_point_id), "road": r.road, "km": round(r.km, 2), "mvkm": round(r.mvkm, 1),
                     "ksi": round(r.ksi, 2), "rate": round(r.ksi_rate, 1), "rate_eb": round(r.ksi_rate_eb, 1)} for r in top.itertuples()],
    }, pretty=True)

    return checks


def meta(slug: str, cfg: dict, years: list[int], n: int, resident: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "United Kingdom", "country_code": "GB",
        "nation": cfg["nation"], "centre": cfg["centre"],
        "boundary": {"description": f"The area governed by {cfg['council']} (local authority {cfg['lad']})",
                     "source": "ONS Open Geography Portal: Local Authority Districts and Wards (December 2011)",
                     "url": "https://geoportal.statistics.gov.uk/"},
        "population": {"value": resident, "year": 2021, "source": "ONS, Census 2021 (table TS001), usual residents, via Nomis",
                       "url": "https://www.nomisweb.co.uk/datasets/c2021ts001"},
        "years": [years[0], years[-1]],
        "definitions": stats19.DEFINITIONS, "severity_map": stats19.SEVERITY_MAP, "user_map": stats19.USER_MAP,
        "comparable": {"ksi": "stats19"},
        "levels": [{"key": "wards", "label": "Wards", "count": n, "boundary": "2011 wards"}],
        "match": "Collisions placed in the 2011 ward they happened in (strictly inside, or within 100 m of an edge)",
        "links": "Stretches of motorway and A road around each DfT count point, rebuilt from OS Open Roads; collisions on a "
                 "numbered major road are matched to the nearest link with that number within 50 m",
        "sources": stats19.SOURCES + [{"name": "ONS Open Geography Portal boundaries", "url": "https://geoportal.statistics.gov.uk/",
                                       "licence": "Open Government Licence v3.0"}],
        "attribution": ("Contains public sector information licensed under the Open Government Licence v3.0: DfT and ONS. "
                        "Contains National Statistics and OS data, Crown copyright and database right."),
        "caveats": stats19.CAVEATS + ([cfg["note"]] if cfg.get("note") else []),  # a city's own note, where it has one
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
