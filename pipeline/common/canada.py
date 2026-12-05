"""Canada: census tract and municipal boundaries (Statistics Canada's ArcGIS service) and 2021 Census populations
(Statistics Canada's Web Data Service full tables; the www12 site refuses automated downloads)."""
from __future__ import annotations

import io
import json
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from .fetch import UA, fetch, get_json
from .schema import dirs

GEO = "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer"
WDS = "https://www150.statcan.gc.ca/t1/wds/rest/getFullTableDownloadCSV/{}/en"
CT, CSD = 11, 9


def layer(n: int, where: str, page: int = 150) -> gpd.GeoDataFrame:
    """Every feature of a Statistics Canada boundary layer matching `where`, page by page, in WGS84. The server
    sometimes fails on a page of large polygons, so a failing page is retried in smaller pieces."""
    import time
    feats, offset, size = [], 0, page
    while True:
        try:
            r = requests.get(f"{GEO}/{n}/query", headers=UA, timeout=300, params={
                "where": where, "outFields": "*", "f": "geojson", "outSR": 4326, "resultOffset": offset,
                "resultRecordCount": size, "maxAllowableOffset": 0.00005})  # about 5 m
            r.raise_for_status()
        except requests.HTTPError:
            if size <= 5:
                raise
            size = max(size // 3, 5)
            time.sleep(2)
            continue
        got = r.json().get("features", [])
        feats += got
        if len(got) < size and size == page:
            break
        if not got:
            break
        offset += len(got)
        size = page
    return gpd.GeoDataFrame.from_features(feats, crs=4326)


def population(table: str) -> pd.Series:
    """2021 Census population by DGUID from a Statistics Canada full table (98100014 census tracts, 98100002 municipalities)."""
    raw, _, _ = dirs("ca", web=False)
    z = fetch(get_json(WDS.format(table))["object"], raw / f"{table}-eng.zip")
    with zipfile.ZipFile(z) as f:
        name = next(n for n in f.namelist() if n.endswith(".csv") and "MetaData" not in n)
        df = pd.read_csv(io.BytesIO(f.read(name)), dtype=str, encoding="utf-8-sig")
    col = next(c for c in df.columns if c.lower().startswith("population and dwelling counts") and "Population, 2021" in c)
    return pd.to_numeric(df.set_index("DGUID")[col], errors="coerce").dropna()  # census tables are wide: one column each


def population_2016(table: str = "98100002") -> pd.Series:
    """2016 Census population by 2021 DGUID, from the same full table's 2016 column (98100002: municipalities)."""
    raw, _, _ = dirs("ca", web=False)
    z = fetch(get_json(WDS.format(table))["object"], raw / f"{table}-eng.zip")
    with zipfile.ZipFile(z) as f:
        name = next(n for n in f.namelist() if n.endswith(".csv") and "MetaData" not in n)
        df = pd.read_csv(io.BytesIO(f.read(name)), dtype=str, encoding="utf-8-sig")
    col = next(c for c in df.columns if "Population, 2016" in c)
    return pd.to_numeric(df.set_index("DGUID")[col], errors="coerce").dropna()


def city_tracts(csduid: str, cmauid: str, crs: int) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, int]:
    """Census tracts whose interior point lies inside a municipality, with 2021 populations, the municipality, and
    the municipality's 2021 population."""
    raw, _, _ = dirs("ca", web=False)
    f = raw / f"tracts_{cmauid}.geojson"
    if not f.exists():
        layer(CT, f"CTUID LIKE '{cmauid}%'").to_file(f, driver="GeoJSON")  # a tract's ID starts with its CMA's
    cf = raw / f"csd_{csduid}.geojson"
    if not cf.exists():
        layer(CSD, f"CSDUID = '{csduid}'").to_file(cf, driver="GeoJSON")
    city = gpd.read_file(cf).to_crs(crs)
    t = gpd.read_file(f).to_crs(crs)
    t = t[t.representative_point().within(city.union_all()).values].copy()
    pop = population("98100014")  # census tracts (98100015 is dissemination areas, which left tracts at zero)
    t["resident"] = t["DGUID"].map(pop).fillna(0)
    return t, city, int(population("98100002")[city["DGUID"].iloc[0]])


WORKDAY_SOURCES = [
    {"name": "Statistics Canada, 2021 Census, Table 98-10-0496-01 (employed labour force by census tract of work)",
     "url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810049601", "licence": "Statistics Canada Open Licence"},
    {"name": "Statistics Canada, 2021 Census, Table 98-10-0478-01 (place of work status by census tract of residence)",
     "url": "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810047801", "licence": "Statistics Canada Open Licence"},
]
WORKDAY_CAVEAT = ("Workday population is residents, minus employed residents who work at home or at a usual workplace, plus the people "
                  "who work in each area (at home or at a usual workplace), from the 2021 Census, taken in May 2021 during the pandemic, "
                  "when many people worked from home. People with no fixed workplace are counted at home.")


def _wide(table: str) -> pd.DataFrame:
    raw, _, _ = dirs("ca", web=False)
    z = fetch(get_json(WDS.format(table))["object"], raw / f"{table}-eng.zip")
    with zipfile.ZipFile(z) as f:
        name = next(n for n in f.namelist() if n.endswith(".csv") and "MetaData" not in n)
        return pd.read_csv(io.BytesIO(f.read(name)), dtype=str, encoding="utf-8-sig")


def workday_delta() -> pd.Series:
    """For every census tract (by CTUID): people working there (usual place of work, or at home) minus employed residents
    who work at home or at a usual place of work, 2021 Census (25% sample). Adding it to residents gives the workday population."""
    w = _wide("98100496")
    w = w[w["DGUID"].str.contains("S0507") & w.iloc[:, 3].str.startswith("Total")]
    workers = pd.to_numeric(w[next(c for c in w.columns if "Total - Total income" in c)], errors="coerce").fillna(0)
    workers.index = w["DGUID"].str[-10:].values
    e = _wide("98100478")
    e = e[e["DGUID"].str.contains("S0507") & e.iloc[:, 3].str.startswith("Total")]
    col = lambda key: pd.to_numeric(e[next(c for c in e.columns if key in c)], errors="coerce").fillna(0)
    leaving = col("Worked at home[") + col("Usual place of work[")
    leaving.index = e["DGUID"].str[-10:].values
    idx = workers.index.union(leaving.index)
    return workers.reindex(idx).fillna(0) - leaving.reindex(idx).fillna(0)
