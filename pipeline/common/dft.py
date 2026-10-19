"""DfT data shared by every British city: road traffic counts and the value of preventing a casualty."""
from __future__ import annotations

import re
import zipfile

import pandas as pd
import requests

from .exposure import KM_PER_MILE
from .fetch import UA, fetch
from .schema import ROOT, dirs

TRAFFIC = "https://storage.googleapis.com/dft-statistics/road-traffic/downloads/data-gov-uk"
TABLES = "https://www.gov.uk/government/statistical-data-sets/reported-road-accidents-vehicles-and-casualties-tables-for-great-britain"
RAS4001 = "https://assets.publishing.service.gov.uk/media/6ab260708cb3c0580e500f9a/ras4001.ods"  # as of October 2026
MIRROR = ROOT.parent / "london-road-safety" / "data" / "raw"
START = 2010
AADF_COLS = ["count_point_id", "year", "region_name", "local_authority_name", "local_authority_code", "road_name",
             "road_category", "road_type", "start_junction_road_name", "end_junction_road_name", "easting", "northing",
             "latitude", "longitude", "link_length_km", "estimation_method", "pedal_cycles", "two_wheeled_motor_vehicles",
             "cars_and_taxis", "buses_and_coaches", "LGVs", "all_HGVs", "all_motor_vehicles"]


def aadf() -> pd.DataFrame:
    """Annual average daily flow at every DfT count point in Great Britain since 2010 (major and minor roads).
    Only major-road count points have link lengths, so only they give traffic in vehicle-km."""
    raw, interim, _ = dirs("gb", web=False)
    pq = interim / "dft_aadf.parquet"
    if not pq.exists():
        csv = raw / "dft_traffic_counts_aadf.csv"
        mirror = MIRROR / "traffic" / "dft_traffic_counts_aadf.csv"
        if not csv.exists() and mirror.exists():
            fetch("", csv, mirror=mirror)
        if not csv.exists():
            z = fetch(f"{TRAFFIC}/dft_traffic_counts_aadf.zip", raw / "dft_traffic_counts_aadf.zip")
            with zipfile.ZipFile(z) as f:
                name = next(n for n in f.namelist() if n.endswith(".csv"))
                csv.write_bytes(f.read(name))
            z.unlink()
        header = pd.read_csv(csv, nrows=0).columns
        df = pd.read_csv(csv, usecols=[c for c in AADF_COLS if c in header], low_memory=False)
        df = df[df["year"] >= START]
        df.to_parquet(pq, index=False, compression="zstd")
        print(f"  {pq.name}: {len(df):,} rows, {pq.stat().st_size / 1e6:.0f} MB")
        csv.unlink()
    return pd.read_parquet(pq)


def la_traffic() -> pd.DataFrame:
    """DfT's estimates of motor traffic on all roads in each local authority: million vehicle-km by code and year."""
    raw, _, _ = dirs("gb", web=False)
    f = fetch(f"{TRAFFIC}/local_authority_traffic.csv", raw / "local_authority_traffic.csv",
              mirror=MIRROR / "traffic" / "local_authority_traffic.csv")
    la = pd.read_csv(f)
    code = next(c for c in la.columns if c in ("local_authority_code", "ons_code", "local_authority_ons_code"))
    la["mvkm"] = la["all_motor_vehicles"] * KM_PER_MILE / 1e6  # the file gives vehicle miles
    return la.pivot_table(index=code, columns="year", values="mvkm", aggfunc="sum")


def casualty_values() -> dict:
    """DfT table RAS4001: the average value of preventing a reported casualty, at the latest prices."""
    raw, _, _ = dirs("gb", web=False)
    dest = raw / "ras4001.ods"
    if not dest.exists():
        url = RAS4001
        try:
            page = requests.get(TABLES, headers=UA, timeout=60).text
            url = re.findall(r"https://assets\.publishing\.service\.gov\.uk[^\"']*ras4001\.ods", page)[0]
        except Exception:
            pass
        fetch(url, dest, mirror=MIRROR / "ras4001.ods")
    x = pd.read_excel(dest, engine="odf", sheet_name="Average_value", header=4).iloc[:, :4]
    x.columns = ["data_year", "price_year", "severity", "per_casualty"]
    x = x[pd.to_numeric(x["data_year"], errors="coerce").notna()]
    latest = x[x["data_year"] == x["data_year"].max()]
    v = latest.set_index("severity")["per_casualty"]
    return {"currency": "GBP", "price_year": int(latest["price_year"].iloc[0]), "fatal": round(float(v["Fatal"])),
            "serious": round(float(v["Serious"])), "slight": round(float(v["Slight"])), "source": "DfT RAS4001"}
