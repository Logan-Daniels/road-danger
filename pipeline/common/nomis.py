"""Census tables for England and Wales from Nomis (ONS), by 2011 ward and local authority."""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import requests

from .fetch import UA

NOMIS = "https://www.nomisweb.co.uk/api/v01/dataset"
WARDS_2011, LAS = "TYPE295", "TYPE464"


def dataset_id(table: str, default: str) -> str:
    """Nomis's dataset id for a census table name such as WD102EW."""
    try:
        d = requests.get(f"{NOMIS}/def.sdmx.json", params={"search": f"*{table}*"}, headers=UA, timeout=60).json()
        for k in d["structure"]["keyfamilies"]["keyfamily"]:
            if k["name"]["value"].startswith(table):
                return k["id"]
    except Exception:
        pass
    return default


def table(name: str, default_id: str, cell: str, dest: Path, value: str = "population",
          geographies: tuple[str, ...] = (WARDS_2011, LAS)) -> pd.Series:
    """One cell of a census table (for example "All usual residents") for every area of the given types,
    cached as a CSV with columns geography_code, geography_name and `value`."""
    if not dest.exists():
        ds = dataset_id(name, default_id)
        frames = []
        for geo in geographies:
            offset = 0
            while True:
                params = {"geography": geo, "measures": "20100", "recordlimit": 25000, "recordoffset": offset,
                          "select": "geography_code,geography_name,cell_name,obs_value"}
                text = ""
                for extra in ({"rural_urban": "0"}, {}):  # some tables split by rural and urban areas, others don't
                    r = requests.get(f"{NOMIS}/{ds}.data.csv", params={**params, **extra}, headers=UA, timeout=180)
                    if r.status_code == 200 and r.text.strip():
                        text = r.text
                        break
                if not text:
                    raise RuntimeError(f"Nomis returned no data for {name} ({ds}, {geo})")
                page = pd.read_csv(io.StringIO(text))
                frames.append(page)
                if len(page) < 25000:
                    break
                offset += 25000
        df = pd.concat(frames, ignore_index=True)
        df.columns = [c.lower() for c in df.columns]
        df = df[df["cell_name"].str.strip().str.lower() == cell.lower()].drop_duplicates("geography_code")
        df = df[["geography_code", "geography_name", "obs_value"]].rename(columns={"obs_value": value})
        dest.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(dest, index=False)
        print(f"  {dest.name}: {len(df):,} areas from {name} ({ds})")
    df = pd.read_csv(dest)
    col = value if value in df.columns else df.columns[-1]
    return df.set_index("geography_code")[col]
