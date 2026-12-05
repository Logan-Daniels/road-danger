"""Australian Bureau of Statistics helpers: 2021 SA2 units inside a local government area, from the ABS's ArcGIS
services, and the latest estimated resident population by SA2, from the ABS Data API (no key needed). The ERP file
covers every SA2 in Australia and is shared by all Australian cities in data/raw/au/."""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

from .fetch import UA
from .schema import ROOT

ASGS = "https://geo.abs.gov.au/arcgis/rest/services/ASGS2021"
ERP = "https://data.api.abs.gov.au/rest/data/ABS,ABS_ANNUAL_ERP_ASGS2021,1.2.0/all"
ERP_FILE = ROOT / "data" / "raw" / "au" / "erp_sa2.csv"


def layer(name: str, params: dict) -> gpd.GeoDataFrame:
    r = requests.get(f"{ASGS}/{name}/MapServer/0/query", headers=UA, timeout=300,
                     params={"outFields": "*", "f": "geojson", "outSR": 4326, "maxAllowableOffset": 0.00005, **params})
    r.raise_for_status()
    return gpd.GeoDataFrame.from_features(r.json()["features"], crs=4326)


def sa2_in_lga(path: Path, lga_name: str, crs: int) -> gpd.GeoDataFrame:
    """The SA2s whose interior point lies inside the named 2021 LGA, with columns id and name, in the given CRS."""
    if not path.exists():
        lga = layer("LGA", {"where": f"LGA_NAME_2021 = '{lga_name}'"}).to_crs(crs)
        x0, y0, x1, y1 = lga.to_crs(4326).total_bounds
        sa = layer("SA2", {"where": "1=1", "geometry": f"{x0},{y0},{x1},{y1}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                           "spatialRel": "esriSpatialRelIntersects"}).to_crs(crs)
        sa[sa.representative_point().within(lga.union_all()).values].to_crs(4326).to_file(path, driver="GeoJSON")
    z = gpd.read_file(path).to_crs(crs)
    code = next(c for c in z.columns if c.lower() == "sa2_code_2021")
    name = next(c for c in z.columns if c.lower() == "sa2_name_2021")
    z["id"], z["name"] = z[code].astype(str), z[name]
    return z


def erp_sa2(codes: list[str]) -> tuple[pd.Series, int]:
    """Each SA2's estimated resident population in the latest year published, and that year."""
    if not ERP_FILE.exists():
        ERP_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(ERP, params={"startPeriod": 2023}, headers={**UA, "Accept": "application/vnd.sdmx.data+csv;labels=both"}, timeout=600)
        r.raise_for_status()
        ERP_FILE.write_bytes(r.content)
    e = pd.read_csv(ERP_FILE, dtype=str)
    col = lambda prefix: next(c for c in e.columns if c.startswith(prefix))
    region, kind, period, value = col("ASGS_2021"), col("REGION_TYPE"), col("TIME_PERIOD"), col("OBS_VALUE")
    keep = e[kind].str.startswith("SA2") & e[col("MEASURE")].str.startswith("ERP")
    e = e[keep].assign(code=lambda d: d[region].str.split(":").str[0].str.strip(), year=lambda d: d[period].str[:4].astype(int),
                       value=lambda d: pd.to_numeric(d[value], errors="coerce"))
    latest = int(e.year.max())
    return e[e.year == latest].set_index("code").value.reindex(codes).fillna(0), latest


WPP = "https://www.abs.gov.au/census/find-census-data/datapacks/download/2021_WPP_SA2_for_AUS_short-header.zip"
WPP_FILE = ROOT / "data" / "raw" / "au" / "wpp_sa2_2021.zip"
G46 = "https://data.api.abs.gov.au/rest/data/ABS,C21_G46_SA2,1.0.0/3.5._T..SA2."
G46_FILE = ROOT / "data" / "raw" / "au" / "g46_employed_sa2_2021.csv"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
WORKDAY_SOURCES = [
    {"name": "Australian Bureau of Statistics, 2021 Census Working Population Profile DataPack (employed people by place of work, SA2)",
     "url": "https://www.abs.gov.au/census/find-census-data/datapacks", "licence": "Creative Commons Attribution 4.0 International"},
    {"name": "Australian Bureau of Statistics, 2021 Census G46 labour force status by SA2 (employed people by place of usual residence)",
     "url": "https://data.api.abs.gov.au/", "licence": "Creative Commons Attribution 4.0 International"},
]
WORKDAY_CAVEAT = ("Workday population is residents, minus employed residents, plus the people who work in each area, from the 2021 Census. "
                  "Census night (10 August 2021) fell during a pandemic lockdown in Sydney and Melbourne and just after one in Brisbane, "
                  "so commuting may differ from a normal year.")


def workday_sa2(residents: pd.Series) -> pd.Series:
    """Residents (indexed by SA2 code), minus employed residents, plus employed people by place of work, 2021 Census."""
    import io
    import zipfile
    if not WPP_FILE.exists():
        WPP_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(WPP, headers=BROWSER, timeout=900)
        r.raise_for_status()
        WPP_FILE.write_bytes(r.content)
    z = zipfile.ZipFile(WPP_FILE)
    name = next(n for n in z.namelist() if n.endswith("W01B_AUST_POW_SA2.csv"))
    w = pd.read_csv(z.open(name), dtype={"POW_SA2_CODE_2021": str}).set_index("POW_SA2_CODE_2021")["P_Tot_Tot"]
    e = employed_sa2()
    idx = residents.index
    return (residents - e.reindex(idx).fillna(0) + w.reindex(idx).fillna(0)).clip(lower=0)


def employed_sa2() -> pd.Series:
    """Employed people by SA2 of usual residence, 2021 Census (G46, persons, all ages)."""
    if not G46_FILE.exists():
        G46_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(G46, params={"startPeriod": 2021}, headers={**UA, "Accept": "application/vnd.sdmx.data+csv"}, timeout=600)
        r.raise_for_status()
        G46_FILE.write_bytes(r.content)
    e = pd.read_csv(G46_FILE, dtype=str)
    return pd.Series(pd.to_numeric(e["OBS_VALUE"], errors="coerce").values, index=e["REGION"].values)


def employed_in(areas: gpd.GeoDataFrame, crs: int) -> pd.Series:
    """Employed residents (2021 Census) in areas that aren't SA2s, sharing each overlapping SA2's count by area."""
    x0, y0, x1, y1 = areas.to_crs(4326).total_bounds
    sa = layer("SA2", {"where": "1=1", "geometry": f"{x0},{y0},{x1},{y1}", "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                       "spatialRel": "esriSpatialRelIntersects"}).to_crs(crs)
    code = next(c for c in sa.columns if c.lower() == "sa2_code_2021")
    sa["emp"] = employed_sa2().reindex(sa[code].astype(str)).fillna(0).values
    sa["whole"] = sa.area
    bits = gpd.overlay(sa[["emp", "whole", "geometry"]], areas[["id", "geometry"]].to_crs(crs), how="intersection")
    bits["share"] = bits.emp * bits.area / bits.whole
    return bits.groupby("id").share.sum()


# The 2016 Census, the last before the pandemic (Logan's choice, DECISIONS.md 2026-12-05): workers by place of work (WPP
# W01B) and employed residents (GCP G43B) by 2016 SA2, carried onto 2021 SA2s by the ABS's population-weighted
# correspondence, and added to current residents. Replaces workday_sa2 (2021) in the builders; the city's rates use its
# whole-area 2016 ratio (common/workday_city.py).
D16 = ROOT / "data" / "raw" / "au" / "2016"
DP16 = "https://www.abs.gov.au/census/find-census-data/datapacks/download/{name}.zip"
CG16 = ("https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/"
        "access-and-downloads/correspondences/CG_SA2_2016_SA2_2021.csv")
WORKDAY_SOURCES_2016 = [
    {"name": "Australian Bureau of Statistics, 2016 Census DataPacks: Working Population Profile (W01B, employed people by place of work) and General Community Profile (G43B, employed residents), by SA2",
     "url": "https://www.abs.gov.au/census/find-census-data/datapacks", "licence": "Creative Commons Attribution 4.0 International"},
    {"name": "Australian Bureau of Statistics, correspondence from 2016 SA2s to 2021 SA2s (CG_SA2_2016_SA2_2021)", "url": CG16,
     "licence": "Creative Commons Attribution 4.0 International"},
]
WORKDAY_CAVEAT_2016 = ("Workday population comes from the 2016 Census (the last before the pandemic: the 2021 Census fell during lockdowns): "
                       "residents, minus employed residents, plus the people who work there. The city's rates apply its 2016 ratio of workday "
                       "population to residents to its current residents; the map adds each area's 2016 commuting, carried onto today's areas by "
                       "the ABS's correspondence, to its current residents.")


def _dp16(pack: str, part: str, col: str) -> pd.Series:
    import zipfile
    name = f"2016_{pack}_SA2_for_AUS_short-header"
    f = D16 / f"{name}.zip"
    if not f.exists():
        D16.mkdir(parents=True, exist_ok=True)
        r = requests.get(DP16.format(name=name), headers=BROWSER, timeout=900)
        r.raise_for_status()
        f.write_bytes(r.content)
    z = zipfile.ZipFile(f)
    member = next(n for n in z.namelist() if n.endswith(f"{part}_AUS_SA2.csv"))
    d = pd.read_csv(z.open(member), dtype=str)
    key = next(c for c in d.columns if c.upper().startswith("SA2_"))
    return pd.to_numeric(d.set_index(key)[col], errors="coerce").fillna(0)


def workday_sa2_2016(residents: pd.Series) -> pd.Series:
    """Residents (indexed by 2021 SA2 code), minus 2016 employed residents, plus 2016 workers by place of work, both
    carried from 2016 SA2s to 2021 SA2s by the correspondence's population ratios."""
    f = D16 / "CG_SA2_2016_SA2_2021.csv"
    if not f.exists():
        D16.mkdir(parents=True, exist_ok=True)
        r = requests.get(CG16, headers=BROWSER, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    cg = pd.read_csv(f, dtype=str, encoding="utf-8-sig")
    cg["ratio"] = pd.to_numeric(cg["RATIO_FROM_TO"], errors="coerce").fillna(0)
    moved = lambda v: (cg.assign(x=cg["SA2_MAINCODE_2016"].map(v).fillna(0) * cg["ratio"]).groupby("SA2_CODE_2021")["x"].sum())
    emp, work = moved(_dp16("GCP", "G43B", "P_Tot_Emp_Tot")), moved(_dp16("WPP", "W01B", "P_Tot_Tot"))
    idx = residents.index.astype(str)
    # each area's 2016 commuting (workers in, minus employed residents) added to its current residents: scaling the
    # 2016 ratio instead would multiply new homes in central areas by their commuting, overstating growing centres
    out = residents.values - emp.reindex(idx).fillna(0).values + work.reindex(idx).fillna(0).values
    return pd.Series(out, index=residents.index).clip(lower=0)
