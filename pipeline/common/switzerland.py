"""Swiss road traffic accidents with personal injury, from the Federal Roads Office's (ASTRA) open accident locations.

Every police-registered injury accident since 2011, with its worst injury (as1 fatal, as2 serious, as3 light), flags
for an involved pedestrian, bicycle or motorcycle, the municipality (BFS number) and coordinates in LV95 (EPSG:2056).
The national CSV (about 150 MB) is cut to the big cities' municipalities and kept as Parquet; the download is deleted."""
from __future__ import annotations

import zipfile

import pandas as pd

from .fetch import fetch
from .schema import ROOT

ASTRA = ("https://data.geo.admin.ch/ch.astra.unfaelle-personenschaeden_alle/unfaelle-personenschaeden_alle/"
         "unfaelle-personenschaeden_alle_2056.csv.zip")
ASTRA_PAGE = "https://opendata.swiss/de/dataset/strassenverkehrsunfallorte"
RAW = ROOT / "data" / "raw" / "ch"
CUT = RAW / "astra_cities.parquet"
CITIES = {261: "Zürich", 6621: "Genève", 2701: "Basel", 351: "Bern", 5586: "Lausanne", 230: "Winterthur", 1061: "Luzern",
          3203: "St. Gallen", 5192: "Lugano", 371: "Biel/Bienne"}  # BFS municipality numbers kept in the cut
COLS = ["AccidentSeverityCategory", "AccidentInvolvingPedestrian", "AccidentInvolvingBicycle", "AccidentInvolvingMotorcycle",
        "AccidentLocation_CHLV95_E", "AccidentLocation_CHLV95_N", "CantonCode", "MunicipalityCode", "AccidentYear", "RoadType"]
SEV = {"as1": "fatal", "as2": "serious", "as3": "slight"}


def cut() -> pd.DataFrame:
    if not CUT.exists():
        z = fetch(ASTRA, RAW / "astra_2056.csv.zip")
        with zipfile.ZipFile(z) as f:
            d = pd.read_csv(f.open("RoadTrafficAccidentLocations.csv"), usecols=COLS, encoding="utf-8-sig", low_memory=False)
        d = d[d["MunicipalityCode"].isin(CITIES)].copy()
        for col in ("AccidentInvolvingPedestrian", "AccidentInvolvingBicycle", "AccidentInvolvingMotorcycle"):
            d[col] = d[col].astype(str).str.lower().isin(["true", "1"])
        d.to_parquet(CUT, index=False)
        z.unlink()
    return pd.read_parquet(CUT)


def accidents(municipality: int) -> pd.DataFrame:
    """One municipality's injury accidents, each with its worst injury and its most vulnerable party."""
    a = cut()
    a = a[(a["MunicipalityCode"] == municipality) & a["AccidentSeverityCategory"].isin(SEV)].copy()
    a["year"] = a["AccidentYear"].astype(int)
    for code, sev in SEV.items():
        a[sev] = (a["AccidentSeverityCategory"] == code).astype(int)
    a["road_user"] = "Car occupant"
    a.loc[a["AccidentInvolvingMotorcycle"], "road_user"] = "Motorcyclist"
    a.loc[a["AccidentInvolvingBicycle"], "road_user"] = "Cyclist"
    a.loc[a["AccidentInvolvingPedestrian"], "road_user"] = "Pedestrian"
    return a.rename(columns={"AccidentLocation_CHLV95_E": "E", "AccidentLocation_CHLV95_N": "N"})


STATPOP = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/27965868/master"  # STATPOP 2022 geodata (hectare grid)
STATPOP_PAGE = "https://www.bfs.admin.ch/bfs/de/home/dienstleistungen/geostat/geodaten-bundesstatistik/gebaeude-wohnungen-haushalte-personen/bevoelkerung-haushalte-ab-2010.html"
GRID = RAW / "statpop2022_ha.parquet"
GMDE = RAW / "statpop2022_gmde.csv"


def statpop_cells() -> pd.DataFrame:
    """Residents (end of 2022) in each populated hectare: lower-left corners in LV95. Cells of 1 to 3 people are
    published as 3, for confidentiality."""
    if not GRID.exists():
        z = fetch(STATPOP, RAW / "statpop2022.zip")
        with zipfile.ZipFile(z) as f:
            d = pd.read_csv(f.open("ag-b-00.03-vz2022statpop/STATPOP2022.csv"), sep=None, engine="python", usecols=["E_KOORD", "N_KOORD", "B22BTOT"])
            g = pd.read_csv(f.open("ag-b-00.03-vz2022statpop/STATPOP2022_GMDE.csv"), sep=None, engine="python")
        d.to_parquet(GRID, index=False)
        g.to_csv(GMDE, index=False)
        z.unlink()
    return pd.read_parquet(GRID)


def municipal_population(bfs: int) -> int:
    """The municipality's residents at the end of 2022 (STATPOP), the same basis as the grid."""
    statpop_cells()
    g = pd.read_csv(GMDE)
    num = next(c for c in g.columns if c.upper().startswith("GDENR") or c.upper() == "GMDE" or "GDE" in c.upper())
    tot = next(c for c in g.columns if c.upper().endswith("BTOT"))
    return int(g.loc[g[num] == bfs, tot].sum())


def grid_population(areas, id_col: str = "id") -> pd.Series:
    """STATPOP residents in each area, summing the hectares whose centres fall inside it."""
    import geopandas as gpd
    a = areas.to_crs(2056)
    x0, y0, x1, y1 = a.total_bounds
    c = statpop_cells()
    c = c[c["E_KOORD"].between(x0 - 100, x1 + 100) & c["N_KOORD"].between(y0 - 100, y1 + 100)]
    pts = gpd.GeoDataFrame(c, geometry=gpd.points_from_xy(c["E_KOORD"] + 50, c["N_KOORD"] + 50), crs=2056)
    hit = gpd.sjoin(pts, a[[id_col, "geometry"]], predicate="within", how="inner")
    hit = hit[~hit.index.duplicated()]
    return hit.groupby(id_col)["B22BTOT"].sum().reindex(areas[id_col]).fillna(0).astype(int)

