"""City-wide workday population from the last census before the pandemic, for cities whose map areas have only a
census taken during COVID lockdowns (Logan's choice, DECISIONS.md 2026-12-05). pipeline.index applies this ratio of
workday population to residents to the city's headline residents instead of the ratio over its map areas; the map's
areas keep their own census, and the page says which each uses.

Australia: the 2016 Census DataPacks, by local government area or greater capital city area: residents (G01), minus
employed residents (G43B), plus the people who work there (Working Population Profile, W01B), the same definition as
the 2021 figures in common/abs.py. Canada: still to come (the 2016 counts by census tract of work exist only as a
custom tabulation; the municipal commuting flows are the next lead).
"""
from __future__ import annotations

import functools
import zipfile

import pandas as pd
import requests

from .schema import ROOT

RAW = ROOT / "data" / "raw" / "au" / "2016"
URL = "https://www.abs.gov.au/census/find-census-data/datapacks/download/{name}.zip"
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
AU = {"sydney": ("LGA", "LGA17200"), "brisbane": ("LGA", "LGA31000"), "goldcoast": ("LGA", "LGA33430"),
      "adelaide": ("GCCSA", "4GADE"), "perth": ("GCCSA", "5GPER")}
AU_SOURCE = {"name": "Australian Bureau of Statistics, 2016 Census DataPacks: General Community Profile (G01, G43B) and Working Population Profile (W01B)",
             "url": "https://www.abs.gov.au/census/find-census-data/datapacks", "licence": "Creative Commons Attribution 4.0 International"}


def _table(pack: str, geo: str, part: str, key: str, col: str) -> pd.Series:
    name = f"2016_{pack}_{geo}_for_AUS_short-header"
    f = RAW / f"{name}.zip"
    if not f.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        r = requests.get(URL.format(name=name), headers=BROWSER, timeout=900)
        r.raise_for_status()
        f.write_bytes(r.content)
    z = zipfile.ZipFile(f)
    member = next(n for n in z.namelist() if n.endswith(f"{part}_AUS_{geo}.csv"))
    return pd.read_csv(z.open(member)).set_index(key)[col]


@functools.cache
def _au(geo: str, code: str) -> dict:
    key = f"{geo}_CODE_2016"
    residents = _table("GCP", geo, "G01", key, "Tot_P_P")[code]
    employed = _table("GCP", geo, "G43B", key, "P_Tot_Emp_Tot")[code]
    working = _table("WPP", geo, "W01B", key, "P_Tot_Tot")[code]
    return {"ratio": round(float((residents - employed + working) / residents), 3), "year": 2016, "when": "the 2016 Census",
            "source": AU_SOURCE}


def override(slug: str) -> dict | None:
    """The city's 2016 ratio of workday population to residents, or None where its map areas' own ratio is used."""
    if slug in AU:
        return _au(*AU[slug])
    return None
