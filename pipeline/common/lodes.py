"""Workday population for US census tracts from the Census Bureau's LEHD Origin-Destination Employment Statistics
(LODES 8): residents, minus residents who have a job (counted where they live, the RAC file), plus jobs (counted where
they are, the WAC file). Primary jobs only (JT01), so someone with two jobs counts once. LODES covers jobs insured
against unemployment and federal jobs, not the self-employed, and it leaves out students and visitors."""
from __future__ import annotations

import pandas as pd
import requests

from .fetch import UA
from .schema import ROOT

FIPS_ABBR = {"06": "ca", "08": "co", "11": "dc", "17": "il", "25": "ma", "36": "ny", "42": "pa", "47": "tn", "48": "tx", "53": "wa", "51": "va"}
BASE = "https://lehd.ces.census.gov/data/lodes/LODES8/{st}/{kind}/{st}_{kind}_S000_JT01_{year}.csv.gz"
CACHE = ROOT / "data" / "raw" / "us" / "lodes"
YEARS = (2023, 2022, 2021)
SOURCE = {"name": "U.S. Census Bureau, LEHD Origin-Destination Employment Statistics (LODES 8), primary jobs by workplace and residence",
          "url": "https://lehd.ces.census.gov/data/", "licence": "Public domain (U.S. government work)"}


def _file(st: str, kind: str, year: int):
    f = CACHE / f"{st}_{kind}_S000_JT01_{year}.csv.gz"
    if not f.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        r = requests.get(BASE.format(st=st, kind=kind, year=year), headers=UA, timeout=900)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        f.write_bytes(r.content)
    return f


def tract_jobs(state_fips: str) -> tuple[pd.DataFrame, int]:
    """Jobs located in each tract and employed residents of each tract, for the latest LODES year with both files."""
    st = FIPS_ABBR[state_fips]
    for year in YEARS:
        w, h = _file(st, "wac", year), _file(st, "rac", year)
        if w and h:
            break
    else:
        raise RuntimeError(f"No LODES files for {st}")
    w = pd.read_csv(w, usecols=["w_geocode", "C000"], dtype={"w_geocode": str})
    h = pd.read_csv(h, usecols=["h_geocode", "C000"], dtype={"h_geocode": str})
    out = pd.DataFrame({"jobs": w.groupby(w.w_geocode.str[:11]).C000.sum(), "workers": h.groupby(h.h_geocode.str[:11]).C000.sum()})
    return out.fillna(0), year


def workday(resident: pd.Series, jobs: pd.DataFrame) -> pd.Series:
    """Residents minus employed residents plus jobs, never below zero; `resident` is indexed by tract GEOID."""
    j = jobs.reindex(resident.index).fillna(0)
    return (resident.fillna(0) - j.workers + j.jobs).clip(lower=0)


def caveat(year: int) -> str:
    return (f"Workday population is residents, minus those with a job, plus the jobs located in each area, from the Census Bureau's LODES {year}. "
            "It covers jobs insured against unemployment and federal jobs, not the self-employed, and leaves out students and visitors.")
