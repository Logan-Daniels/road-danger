"""Scottish cities from STATS19: the Scottish Government's 2011 intermediate zones, 2011 Census residents, DfT traffic
and road-by-road stretches. Scotland runs its own census, and its small-area tables don't include England and Wales's
workday population, so these maps measure residents and traffic only.

    .venv/bin/python -m pipeline.cities.scotland glasgow edinburgh
"""
from __future__ import annotations

import io
import sys

import geopandas as gpd
import pandas as pd
import requests

from ..common import dft, nomis, stats19
from ..common.export import flat_counts, report, write_areas, write_json, yearly
from ..common.exposure import aadf_to_mkm
from ..common.fetch import UA, fetch
from ..common.geo import points_in_areas
from ..common.schema import SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .gb import LADS, ons, road_by_road

IZ_URL = "https://maps.gov.scot/ATOM/shapefiles/SG_IntermediateZoneBdry_2011.zip"
DZ_URL = "https://maps.gov.scot/ATOM/shapefiles/SG_DataZoneBdry_2011.zip"
DAYTIME_URL = "https://www.scotlandscensus.gov.uk/media/atid2oif/workplace-and-daytime-populations-lower-geographies-1.xlsx"
DAYTIME_PAGE = "https://www.scotlandscensus.gov.uk/documents/scotlands-census-2022-workplace-and-daytime-population-tables-datazone"
SPARQL = "https://statistics.gov.scot/sparql"
SAPE_YEAR = 2020  # the latest year statistics.gov.scot has on the 2011 intermediate zones
SAPE_QUERY = """PREFIX qb: <http://purl.org/linked-data/cube#>
PREFIX sdmx: <http://purl.org/linked-data/sdmx/2009/dimension#>
SELECT ?area ?age ?value WHERE {
  ?o qb:dataSet <http://statistics.gov.scot/data/population-estimates-young-and-old> ;
     sdmx:refArea ?area ; sdmx:refPeriod <http://reference.data.gov.uk/id/year/%d> ;
     <http://statistics.gov.scot/def/dimension/age> ?age ;
     <http://statistics.gov.scot/def/dimension/sex> <http://statistics.gov.scot/def/concept/sex/all> ;
     qb:measureType <http://statistics.gov.scot/def/measure-properties/count> ;
     <http://statistics.gov.scot/def/measure-properties/count> ?value .
  FILTER(STRSTARTS(STR(?area), "http://statistics.gov.scot/id/statistical-geography/S02"))
  FILTER(?age IN (<http://statistics.gov.scot/def/concept/age/children-under-16-years>, <http://statistics.gov.scot/def/concept/age/all>))
}"""


def small_area_population() -> pd.DataFrame:
    """NRS small area population estimates for every 2011 intermediate zone: everyone and children under 16, mid-SAPE_YEAR."""
    shared = dirs("scotland", web=False)[0]
    shared.mkdir(parents=True, exist_ok=True)
    f = shared / f"iz_population_{SAPE_YEAR}.csv"
    if not f.exists():
        r = requests.post(SPARQL, data={"query": SAPE_QUERY % SAPE_YEAR}, headers={**UA, "Accept": "text/csv"}, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    d = pd.read_csv(f)
    d["code"], d["age"] = d.area.str.rsplit("/", n=1).str[-1], d.age.str.rsplit("/", n=1).str[-1]
    return d.pivot_table(index="code", columns="age", values="value", aggfunc="sum").rename(columns={"all": "all", "children-under-16-years": "children"})


def daytime(z: gpd.GeoDataFrame) -> pd.Series:
    """Scotland's Census 2022 daytime population of people aged 16 and over (workers at their workplace, everyone else at
    home; Table 5b, on 2011 data zones), summed into the 2011 intermediate zones the data zones nest in."""
    shared = dirs("scotland", web=False)[0]
    shared.mkdir(parents=True, exist_ok=True)
    x = shared / "workplace_daytime_dz_2022.xlsx"
    if not x.exists():
        r = requests.get(DAYTIME_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=600)
        r.raise_for_status()
        x.write_bytes(r.content)
    d = pd.read_excel(x, sheet_name="Table 5b", header=None)
    top = d.index[d.iloc[:, 0].astype(str).str.strip() == "Data zone name"][0]
    t = d.iloc[top + 1:, :4].set_axis(["name", "code", "industry", "count"], axis=1)
    by_dz = pd.to_numeric(t["count"], errors="coerce").fillna(0).groupby(t["code"].astype(str).str.strip()).sum()
    dzf = fetch(DZ_URL, dirs("gb", web=False)[0] / "SG_DataZoneBdry_2011.zip")
    dz = gpd.read_file(f"zip://{dzf}").to_crs(27700)
    pts = gpd.GeoDataFrame({"code": dz["DataZone"].astype(str)}, geometry=dz.representative_point(), crs=27700)
    j = gpd.sjoin(pts, z[["id", "geometry"]], how="inner", predicate="within")
    return by_dz.reindex(j["code"]).fillna(0).groupby(j["id"].values).sum()
CITIES = {
    "glasgow": {"name": "Glasgow", "lad2011": "S12000046", "code": "S12000049", "centre": [55.8642, -4.2518],
                "council": "Glasgow City Council", "dft": "Glasgow City"},
    "edinburgh": {"name": "Edinburgh", "lad2011": "S12000036", "code": "S12000036", "centre": [55.9533, -3.1883],
                  "council": "the City of Edinburgh Council", "dft": "City of Edinburgh"},
    "aberdeen": {"name": "Aberdeen", "lad2011": "S12000033", "code": "S12000033", "centre": [57.1497, -2.0943],
                 "council": "Aberdeen City Council", "dft": "Aberdeen City"},
    "dundee": {"name": "Dundee", "lad2011": "S12000042", "code": "S12000042", "centre": [56.4620, -2.9707],
               "council": "Dundee City Council", "dft": "Dundee City"},
}


def zones(cfg: dict, raw) -> gpd.GeoDataFrame:
    """The 2011 intermediate zones whose interior point lies inside the council's 2011 boundary, with 2011 residents."""
    f = raw / "intermediate_zones_2011.geojson"
    if not f.exists():
        z = fetch(IZ_URL, dirs("gb", web=False)[0] / "SG_IntermediateZoneBdry_2011.zip")
        iz = gpd.read_file(f"zip://{z}").to_crs(27700)
        lad = ons(LADS, where=f"LAD11CD = '{cfg['lad2011']}'").to_crs(27700)
        iz[iz.representative_point().within(lad.union_all()).values].to_crs(4326).to_file(f, driver="GeoJSON")
    iz = gpd.read_file(f).to_crs(27700)
    return iz.rename(columns={"InterZone": "id", "Name": "name", "TotPop2011": "resident"})


def population(code: str) -> tuple[int, int]:
    """The latest mid-year population estimate for a Scottish council area (NRS, through Nomis dataset NM_2002_1)."""
    r = requests.get(f"{nomis.NOMIS}/NM_2002_1.data.csv", headers=UA, timeout=120, params={
        "geography": code, "date": "latest", "gender": 0, "c_age": 200, "measures": 20100,
        "select": "date_name,geography_code,obs_value"})
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = [c.lower() for c in df.columns]
    if df.empty or (df["geography_code"] != code).any():
        raise RuntimeError(f"no population estimate for {code}: {r.text[:200]}")
    return int(df["obs_value"].iloc[0]), int(df["date_name"].iloc[0])


def build(slug: str) -> None:
    cfg = CITIES[slug]
    raw, _, web = dirs(slug)
    z = zones(cfg, raw)
    x0, y0, x1, y1 = z.total_bounds
    col = stats19.collisions(columns=["collision_index", "collision_year", "location_easting_osgr", "location_northing_osgr",
                                      "first_road_class", "first_road_number"])
    col = col[col["location_easting_osgr"].between(x0 - 200, x1 + 200) & col["location_northing_osgr"].between(y0 - 200, y1 + 200)]
    col, outside = points_in_areas(col, "location_easting_osgr", "location_northing_osgr", 27700, z, ["id", "name"], 100)
    col = col.rename(columns={"collision_year": "year"})
    cas = stats19.with_severity(stats19.casualties(col["collision_index"]))
    cas = cas.merge(col[["collision_index", "id", "first_road_class"]], on="collision_index", how="inner")
    cas["counted"] = cas["first_road_class"].isin(stats19.MAJOR_ROAD_CLASSES)
    years = list(range(2010, int(cas["year"].max()) + 1))
    a = dft.aadf()
    a = a[(a["local_authority_name"] == cfg["dft"]) & (a["road_type"] == "Major") & a["year"].between(years[0], years[-1])].copy()
    for src, k in (("all_motor_vehicles", "t"), ("pedal_cycles", "cy"), ("buses_and_coaches", "bu")):
        a[k] = aadf_to_mkm(a[src], a["link_length_km"])
    pts = gpd.GeoDataFrame(a, geometry=gpd.points_from_xy(a["easting"], a["northing"]), crs=27700)
    j = gpd.sjoin_nearest(pts, z[["id", "geometry"]], how="inner", max_distance=150)
    j = j[~j.index.duplicated()]
    tr = {k: j.pivot_table(index="id", columns="year", values=k, aggfunc="sum") for k in ("t", "cy", "bu")}
    codes = list(z["id"])
    sape = small_area_population().reindex(codes)
    res = sape["all"].fillna(z.set_index("id")["resident"])  # mid-2020 estimates, falling back to the 2011 Census
    wd = daytime(z).reindex(codes).fillna(0) + sape["children"].fillna(0)
    print(f"{cfg['name']}: workday population {int(wd.sum()):,} against {int(res.sum()):,} residents (mid-{SAPE_YEAR}); "
          f"zones without estimates {int(sape['all'].isna().sum())}")
    c = flat_counts(cas, "id", codes, years, USERS, SEVERITIES)
    m = flat_counts(cas[cas["counted"]], "id", codes, years, USERS, SEVERITIES)
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVERITIES,
        "values": dft.casualty_values(),
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": SAPE_YEAR, "when": f"NRS small area population estimates, mid-{SAPE_YEAR}"},
                       {"key": "w", "label": "Workday population", "per": 10_000, "year": 2022,
                        "when": f"Scotland's Census 2022 daytime population, with mid-{SAPE_YEAR} children"}],
        "traffic": [{"key": "t", "label": "Motor traffic", "unit": "vehicle-km", "per": 100},
                    {"key": "cy", "label": "Cycle traffic", "unit": "km cycled", "per": 10, "user": "Cyclist"},
                    {"key": "bu", "label": "Bus traffic", "unit": "bus-km", "per": 10, "user": "Bus passenger"}],
        "counted_roads": "major roads (motorways and A roads)",
        "levels": [{"key": "zones", "label": "Neighbourhoods", "file": "areas.geojson", "roads": {"t": "counted", "cy": "counted", "bu": "counted"},
                    "areas": {k: {"pop": [int(res.get(k, 0)), int(wd.get(k, 0))], "c": c[k], "m": m[k],
                                  **{t: yearly(tr[t], k, years, 1 if t == "t" else 2) for t in tr}} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(z, web / "areas.geojson", "id", "name", tolerance=15)
    checks = road_by_road(slug, col, cas, a, z, years, web)
    people, year = population(cfg["code"])
    write_json(web / "summary.json", summarize(slug, cas, years, USERS, people, year, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, len(codes), people, year), pretty=True)
    print(f"{cfg['name']}: {len(col):,} collisions in {len(codes)} intermediate zones ({outside:,} in the box but outside); "
          f"{len(cas):,} casualties, {years[0]} to {years[-1]}; mid-{year} residents {people:,}; links {checks}")
    report(web)


def meta(slug: str, cfg: dict, years: list[int], n: int, people: int, year: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "United Kingdom", "country_code": "GB",
        "nation": "Scotland", "centre": cfg["centre"],
        "boundary": {"description": f"The area governed by {cfg['council']} (council area {cfg['code']})",
                     "source": "ONS Open Geography Portal (council areas, December 2011) and the Scottish Government's 2011 intermediate zones",
                     "url": "https://spatialdata.gov.scot/"},
        "population": {"value": people, "year": year, "source": f"National Records of Scotland, mid-{year} population estimate, via Nomis",
                       "url": "https://www.nomisweb.co.uk/datasets/pestsyoala"},
        "years": [years[0], years[-1]],
        "definitions": stats19.DEFINITIONS, "severity_map": stats19.SEVERITY_MAP, "user_map": stats19.USER_MAP,
        "comparable": {"ksi": "stats19"},
        "levels": [{"key": "zones", "label": "Neighbourhoods", "count": n,
                    "boundary": "2011 intermediate zones, the Scottish Government's statistical neighbourhoods"}],
        "match": "Collisions placed in the 2011 intermediate zone they happened in (strictly inside, or within 100 m of an edge)",
        "links": "Stretches of motorway and A road around each DfT count point, rebuilt from OS Open Roads; collisions on a "
                 "numbered major road are matched to the nearest link with that number within 50 m",
        "sources": stats19.SOURCES[:3] + stats19.SOURCES[4:] + [
            {"name": "Scottish Government, Intermediate Zone Boundaries 2011 (with 2011 Census residents)", "url": IZ_URL,
             "licence": "Open Government Licence v3.0"},
            {"name": "National Records of Scotland, mid-year population estimates, via Nomis", "url": "https://www.nomisweb.co.uk/",
             "licence": "Open Government Licence v3.0"},
            {"name": "National Records of Scotland, small area population estimates (everyone, and children under 16), via statistics.gov.scot",
             "url": "https://statistics.gov.scot/data/population-estimates-young-and-old", "licence": "Open Government Licence v3.0"},
            {"name": "National Records of Scotland, Scotland's Census 2022: workplace and daytime population tables (data zone)", "url": DAYTIME_PAGE,
             "licence": "Open Government Licence v3.0"},
            {"name": "Scottish Government, Data Zone Boundaries 2011", "url": DZ_URL, "licence": "Open Government Licence v3.0"}],
        "attribution": ("Contains public sector information licensed under the Open Government Licence v3.0: DfT, the Scottish "
                        "Government and National Records of Scotland. Contains OS data, Crown copyright and database right."),
        "caveats": [stats19.CAVEATS[0], f"Residents are NRS's small area estimates for mid-{SAPE_YEAR}. Workday population is Scotland's Census 2022 daytime population of people aged 16 and over (people in work counted where they work, everyone else where they live), plus children under 16 where they live (mid-{SAPE_YEAR}).",
                    *stats19.CAVEATS[2:], "The map uses the 2011 council boundary; the headline population uses the current one."],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
