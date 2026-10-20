"""STATS19: police-reported road casualties in Great Britain, shared by every British city.

DfT publishes two national CSVs going back to 1979 (about 2.5 GB). `ensure()` cuts them down once to the
years and columns this project uses, as Parquet in data/interim/gb/, and deletes the CSVs; running it again
after a deletion downloads them again from the URL below."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .fetch import fetch
from .schema import ROOT, dirs

URL = ("https://data.dft.gov.uk/road-accidents-safety-data/"
       "dft-road-casualty-statistics-{}-1979-latest-published-year.csv")
MIRROR = ROOT.parent / "london-road-safety" / "data" / "raw"  # London v1 already holds the same files
START = 2010
TEXT = ["collision_index", "date", "time", "local_authority_ons_district", "local_authority_highway",
        "lsoa_of_accident_location"]
COLLISION_COLS = ["collision_index", "collision_year", "date", "time", "location_easting_osgr", "location_northing_osgr",
                  "longitude", "latitude", "police_force", "collision_severity", "number_of_vehicles",
                  "number_of_casualties", "local_authority_ons_district", "local_authority_highway", "first_road_class",
                  "first_road_number", "second_road_class", "second_road_number", "road_type", "speed_limit",
                  "junction_detail", "urban_or_rural_area", "trunk_road_flag", "lsoa_of_accident_location"]
CASUALTY_COLS = ["collision_index", "collision_year", "vehicle_reference", "casualty_reference", "casualty_class",
                 "casualty_severity", "casualty_type", "age_band_of_casualty", "sex_of_casualty",
                 "casualty_adjusted_severity_serious", "casualty_adjusted_severity_slight"]
MOTORCYCLE = [2, 3, 4, 5, 23, 97]
# STATS19 casualty_type codes in our road-user groups; every other code is Other.
ROAD_USER = {0: "Pedestrian", 1: "Cyclist", **{c: "Motorcyclist" for c in MOTORCYCLE}, 8: "Car occupant",
             9: "Car occupant", 10: "Bus passenger", 11: "Bus passenger"}
MAJOR_ROAD_CLASSES = [1, 2, 3]  # first_road_class: motorway, A(M) and A roads, the roads DfT counts as major


def _cut(kind: str, cols: list[str], dest) -> None:
    raw, _, _ = dirs("gb", web=False)
    name = "collisions" if kind == "collision" else "casualties"
    src = fetch(URL.format(kind), raw / f"stats19_{name}_1979_latest.csv", mirror=MIRROR / f"{name}_1979_latest.csv")
    header = pd.read_csv(src, nrows=0).columns
    use = [c for c in cols if c in header]
    missing = [c for c in cols if c not in header]
    if missing:
        print(f"  note: {src.name} has no column(s) {missing}")
    parts = []
    for chunk in pd.read_csv(src, usecols=use, chunksize=1_000_000, low_memory=False,
                             dtype={c: str for c in TEXT if c in use}):
        chunk["collision_year"] = pd.to_numeric(chunk["collision_year"], errors="coerce")
        parts.append(chunk[chunk["collision_year"] >= START])
    df = pd.concat(parts, ignore_index=True)
    for c in use:
        if c not in TEXT:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df.to_parquet(dest, index=False, compression="zstd")
    print(f"  {dest.name}: {len(df):,} rows, {dest.stat().st_size / 1e6:.0f} MB")
    src.unlink()  # the CSV can be fetched again from URL


def ensure():
    """Paths of the lean collision and casualty Parquet files, building them if needed."""
    _, interim, _ = dirs("gb", web=False)
    col, cas = interim / "stats19_collisions.parquet", interim / "stats19_casualties.parquet"
    if not col.exists():
        _cut("collision", COLLISION_COLS, col)
    if not cas.exists():
        _cut("casualty", CASUALTY_COLS, cas)
    return col, cas


def collisions(columns: list[str] | None = None, forces: list[int] | None = None,
               districts: list[str] | None = None) -> pd.DataFrame:
    """Collisions since 2010, optionally only those recorded by some police forces or in some local authorities."""
    filters = []
    if forces:
        filters.append(("police_force", "in", list(forces)))
    if districts:
        filters.append(("local_authority_ons_district", "in", list(districts)))
    return pd.read_parquet(ensure()[0], columns=columns, filters=filters or None)


def casualties(ids, columns: list[str] | None = None) -> pd.DataFrame:
    """Casualties in the given collisions."""
    cas = pd.read_parquet(ensure()[1], columns=columns)
    return cas[cas["collision_index"].isin(set(ids))].reset_index(drop=True)


def with_severity(cas: pd.DataFrame) -> pd.DataFrame:
    """Each casualty's share of fatal, serious and slight, and their road-user group.

    Serious and slight use DfT's adjusted severities, which correct for police forces moving to injury-based
    recording (CRASH and similar systems, from 2012 onwards; the Met in late 2016). Without the adjustment,
    serious injuries jump when a force switches. Deaths need no adjustment."""
    sev = cas["casualty_severity"]
    adj = cas["casualty_adjusted_severity_serious"]
    fatal = (sev == 1).astype(float)
    serious = np.where(sev == 1, 0.0, adj.where(adj >= 0, (sev == 2).astype(float)))
    out = cas.assign(fatal=fatal, serious=serious)
    out["slight"] = 1.0 - out["fatal"] - out["serious"]
    out["road_user"] = cas["casualty_type"].map(ROAD_USER).fillna("Other")
    return out.rename(columns={"collision_year": "year"})


# What every STATS19 city's meta.json says about definitions, sources and caveats (London's builder keeps its own copy).
DEFINITIONS = {
    "fatal": "Died within 30 days of the collision", "fatal_days": 30,
    "serious": ("Serious injury as defined in STATS19 (for example, a fracture or a hospital stay), using DfT's adjusted "
                "estimates, which correct for police forces moving to injury-based recording"),
    "slight": "Slight injury as defined in STATS19, adjusted in the same way",
    "reported": "Collisions on public roads reported to the police, involving at least one vehicle and one casualty",
}
SEVERITY_MAP = {"fatal": "casualty_severity 1", "serious": "casualty_adjusted_severity_serious",
                "slight": "1 minus fatal and adjusted serious"}
USER_MAP = {"Pedestrian": "casualty_type 0", "Cyclist": "1", "Motorcyclist": "2, 3, 4, 5, 23, 97",
            "Car occupant": "8 (taxi or private hire car), 9 (car)", "Bus passenger": "10 (minibus), 11 (bus or coach)",
            "Other": "every other casualty type, including goods vehicle occupants and e-scooter riders"}
SOURCES = [
    {"name": "DfT road casualty statistics (STATS19)", "url": URL.format("collision"), "licence": "Open Government Licence v3.0"},
    {"name": "DfT road traffic statistics (count points)", "url": "https://roadtraffic.dft.gov.uk/downloads",
     "licence": "Open Government Licence v3.0"},
    {"name": "DfT RAS4001, average value of preventing a reported casualty",
     "url": "https://www.gov.uk/government/statistical-data-sets/reported-road-accidents-vehicles-and-casualties-tables-for-great-britain",
     "licence": "Open Government Licence v3.0"},
    {"name": "2011 Census tables WD102EW, KS101EW and QS701EW, and Census 2021 table TS001, via Nomis",
     "url": "https://www.nomisweb.co.uk/", "licence": "Open Government Licence v3.0"},
    {"name": "OS Open Roads (road geometry for the road-by-road map)", "url": "https://www.ordnancesurvey.co.uk/products/os-open-roads",
     "licence": "Open Government Licence v3.0"},
]
CAVEATS = [
    "Only collisions reported to the police are included; many slight injuries are never reported.",
    "Workday population comes from the 2011 Census because the 2021 Census took place during lockdown.",
    "Traffic is counted only on major roads, so traffic rates compare casualties on major roads with the traffic on them.",
    "2020 and 2021 include lockdowns, when traffic fell sharply.",
]
