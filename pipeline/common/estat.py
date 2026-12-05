"""Japan's 2020 Census through the e-Stat API: residents, employed residents and the people employed in each
municipality and ward, with unknown places of work imputed (不詳補完値, as the Statistics Bureau's own day and night
population ratios use). Needs ESTAT_APP_ID in ~/.config/road-danger/keys.env; without it, Japan has residents only.

Workday population, as everywhere: residents, minus employed residents, plus the people employed there. A ward's 2020
commuting is added to its current residents; a city's rates use its 2020 ratio (common/workday_city.py), as Britain's
use 2011's and Australia's 2016's. Japan's 2020 Census came during the pandemic but without a lockdown, and it asks
where people usually work, so it's used as it stands (the 2025 Census's commuting tables come out in 2027)."""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path

import pandas as pd
import requests

from .fetch import keys

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "jp_estat"
API = "https://api.e-stat.go.jp/rest/3.0/app/json/getStatsData"
RES_TABLE = "0004003061"  # residents (night-time population), cat01 100
EMP_TABLE = "0004019522"  # employed people by place of residence (cat01 0) and by place of work (cat01 1)
SOURCE = {"name": "Statistics Bureau of Japan, 2020 Census, tables 0004003061 and 0004019522 (population and employed people by place of residence and of work, unknowns imputed), via the e-Stat API",
          "url": "https://www.e-stat.go.jp/stat-search/database?statdisp_id=0004019522", "licence": "Government of Japan Standard Terms of Use (compatible with CC BY 4.0)"}
WORKDAY_ENTRY = {"key": "w", "label": "Workday population", "per": 10_000, "year": 2020, "when": "2020 Census place of work, with current residents"}
CAVEAT = ("Workday population is residents, minus employed residents, plus the people employed in each ward, from the 2020 Census "
          "(unknown places of work imputed); each ward's 2020 commuting is added to its current residents, and the city's rates use its 2020 ratio.")


def available() -> bool:
    return bool(keys().get("ESTAT_APP_ID"))


def _get(stats_id: str, params: dict) -> list[dict]:
    tag = hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:12]
    f = RAW / f"{stats_id}_{tag}.json"
    if not f.exists():
        RAW.mkdir(parents=True, exist_ok=True)
        r = requests.get(API, params={"appId": keys()["ESTAT_APP_ID"], "statsDataId": stats_id, **params}, timeout=120)
        r.raise_for_status()
        d = r.json()["GET_STATS_DATA"]
        if d["RESULT"]["STATUS"] != 0:
            raise RuntimeError(f"e-Stat {stats_id}: {d['RESULT']['ERROR_MSG']}")
        f.write_text(json.dumps(d["STATISTICAL_DATA"]["DATA_INF"]["VALUE"], ensure_ascii=False))
    v = json.loads(f.read_text())
    return v if isinstance(v, list) else [v]


@functools.cache
def commuting(codes: tuple[str, ...]) -> pd.DataFrame:
    """2020 residents (r20), employed residents (e_res) and people employed there (e_pow), by area code."""
    area = ",".join(codes)
    num = lambda x: pd.to_numeric(x.get("$"), errors="coerce")
    r = {x["@area"]: num(x) for x in _get(RES_TABLE, {"cdCat01": "100", "cdArea": area})}
    e = _get(EMP_TABLE, {"cdCat01": "0,1", "cdCat02": "0", "cdArea": area})
    res = {x["@area"]: num(x) for x in e if x["@cat01"] == "0"}
    pow_ = {x["@area"]: num(x) for x in e if x["@cat01"] == "1"}
    return pd.DataFrame({"r20": pd.Series(r), "e_res": pd.Series(res), "e_pow": pd.Series(pow_)}).reindex(list(codes))


def workday_areas(residents: pd.Series) -> pd.Series | None:
    """Current residents (indexed by ward code), minus 2020 employed residents, plus 2020 people employed there."""
    if not available():
        return None
    c = commuting(tuple(sorted(residents.index.astype(str))))
    idx = residents.index.astype(str)
    out = residents.values - c.e_res.reindex(idx).fillna(0).values + c.e_pow.reindex(idx).fillna(0).values
    return pd.Series(out, index=residents.index).clip(lower=0)


def city_ratio(code: str) -> float | None:
    """A city's 2020 ratio of workday population to residents (its whole-city row, so moves between wards cancel)."""
    if not available():
        return None
    c = commuting((code,)).iloc[0]
    return float((c.r20 - c.e_res + c.e_pow) / c.r20)
