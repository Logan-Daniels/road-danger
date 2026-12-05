"""City-wide workday population from the last census before the pandemic, for cities whose map areas have only a
census taken during COVID lockdowns (Logan's choice, DECISIONS.md 2026-12-05). pipeline.index applies this ratio of
workday population to residents to the city's headline residents instead of the ratio over its map areas; the map's
areas keep their own census, and the page says which each uses.

Australia: the 2016 Census DataPacks, by local government area or greater capital city area: residents (G01), minus
employed residents (G43B), plus the people who work there (Working Population Profile, W01B), the same definition as
the 2021 figures in common/abs.py. Canada: still to come (the 2016 counts by census tract of work exist only as a
custom tabulation; the municipal commuting flows are the next lead).

The Netherlands (city-wide only, with no figure by area): Statistics Netherlands' employee jobs by municipality of
residence and of work (StatLine 85481NED, December): residents, minus the jobs held by residents (anywhere), plus all
the jobs located in the city. It counts employee jobs, not the self-employed, and jobs rather than people, so it is a
partial source, which Logan allowed with a note (DECISIONS.md, 2026-12-05).
"""
from __future__ import annotations

import functools
import json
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


NL = {"amsterdam": "GM0363", "rotterdam": "GM0599", "thehague": "GM0518", "utrecht": "GM0344", "eindhoven": "GM0772", "groningen": "GM0014",
      "tilburg": "GM0855", "almere": "GM0034", "breda": "GM0758", "nijmegen": "GM0268", "apeldoorn": "GM0200", "haarlem": "GM0392",
      "arnhem": "GM0202", "enschede": "GM0153", "amersfoort": "GM0307"}
NL_API = "https://opendata.cbs.nl/ODataApi/OData/85481NED/TypedDataSet"
NL_SOURCE = {"name": "Statistics Netherlands (CBS), StatLine 85481NED: employee jobs by region of residence and region of work",
             "url": "https://opendata.cbs.nl/statline/portal.html?_la=nl&_catalog=CBS&tableId=85481NED", "licence": "Creative Commons Attribution 4.0"}


@functools.cache
def _nl(gm: str) -> tuple[float, int]:
    """Jobs located in the municipality minus jobs held by its residents (in jobs), and the December it refers to."""
    f = ROOT / "data" / "raw" / "nl" / f"cbs_85481NED_{gm}.json"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        rows = []
        for flt in (f"WoonregioS eq '{gm}' and WerkregioS eq 'NL00  '", f"WoonregioS eq 'NL00  ' and WerkregioS eq '{gm}'"):
            r = requests.get(NL_API, params={"$filter": flt}, timeout=120)
            r.raise_for_status()
            rows += r.json()["value"]
        f.write_text(json.dumps(rows, indent=1))
    rows = json.loads(f.read_text())
    held = {r["Perioden"]: r["BanenVanWerknemers_1"] for r in rows if r["WoonregioS"] == gm and r["BanenVanWerknemers_1"] is not None}
    located = {r["Perioden"]: r["BanenVanWerknemers_1"] for r in rows if r["WerkregioS"] == gm and r["BanenVanWerknemers_1"] is not None}
    per = max(set(held) & set(located))
    return (located[per] - held[per]) * 1000, int(per[:4])  # the table counts thousands of jobs


def override(slug: str, population: int) -> dict | None:
    """The city's ratio of workday population to residents from a source other than its map areas, or None."""
    if slug in AU:
        return _au(*AU[slug])
    if slug in NL:
        net, year = _nl(NL[slug])
        return {"ratio": round(1 + net / population, 3), "year": year, "source": NL_SOURCE,
                "when": f"Statistics Netherlands' employee jobs, December {year} (the self-employed aren't counted)"}
    return None
