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
