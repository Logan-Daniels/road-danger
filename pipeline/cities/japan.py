"""Japanese cities other than Tokyo from the National Police Agency's open accident data (honhyo), by ward, as for
Tokyo (see pipeline.cities.tokyo for the method): deaths within 24 hours, injuries without a serious/slight split, and
road users from the first two parties. The national files are filtered once to the wards of the big designated cities
(data/raw/japan/honhyo_city_wards.csv). Ward boundaries come from MLIT's National Land Numerical Information (N03).

    .venv/bin/python -m pipeline.cities.japan osaka
"""
from __future__ import annotations

import io
import re
import sys
import zipfile

import geopandas as gpd
import pandas as pd
import requests

from ..common.export import flat_counts, report, write_areas, write_json
from ..common import estat
from ..common.schema import ROOT, SCHEMA_VERSION, SEVERITIES, USERS, dirs
from ..common.summary import summarize
from .tokyo import BROWSER, NPA, NPA_PAGE, kind

SEVS = ["fatal", "slight"]  # the open data don't separate serious injuries, so the map offers killed and injured only

START, LAST = 2019, 2025
CENSUS = "https://www.e-stat.go.jp/stat-search/file-download?statInfId=000040506423&fileKind=0"  # 2025 Census, basic tabulation, table 1-1
SHARED = ROOT / "data" / "raw" / "japan"
POLICE = {"30", "62", "45", "54", "10", "90", "63", "61", "73", "22", "43", "44", "46", "49", "72", "93"}
N03 = "https://nlftp.mlit.go.jp/ksj/gml/data/N03/N03-2024/N03-20240101_{pref}_GML.zip"
OSAKA_WARDS = {"都島区": 102, "福島区": 103, "此花区": 104, "西区": 106, "港区": 107, "大正区": 108, "天王寺区": 109, "浪速区": 111,
               "西淀川区": 113, "東淀川区": 114, "東成区": 115, "生野区": 116, "旭区": 117, "城東区": 118, "阿倍野区": 119, "住吉区": 120,
               "東住吉区": 121, "西成区": 122, "淀川区": 123, "鶴見区": 124, "住之江区": 125, "平野区": 126, "北区": 127, "中央区": 128}
YOKOHAMA_WARDS = {"鶴見区": 101, "神奈川区": 102, "西区": 103, "中区": 104, "南区": 105, "保土ケ谷区": 106, "磯子区": 107, "金沢区": 108,
                  "港北区": 109, "戸塚区": 110, "港南区": 111, "旭区": 112, "緑区": 113, "瀬谷区": 114, "栄区": 115, "泉区": 116, "青葉区": 117,
                  "都筑区": 118}
NAGOYA_WARDS = {"千種区": 101, "東区": 102, "北区": 103, "西区": 104, "中村区": 105, "中区": 106, "昭和区": 107, "瑞穂区": 108, "熱田区": 109,
                "中川区": 110, "港区": 111, "南区": 112, "守山区": 113, "緑区": 114, "名東区": 115, "天白区": 116}
CITIES = {
    "osaka": {"name": "Osaka", "police": "62", "pref": "27", "wards": (102, 128), "centre": [34.6937, 135.5023],
              "pop_url": "https://www.city.osaka.lg.jp/hodoshiryo/cmsfiles/contents/0000686/686882/R8-9_suikei.xlsx",
              "pop_when": "1 September 2026", "pop_page": "https://www.city.osaka.lg.jp/hodoshiryo/toshikeikaku/0000686882.html",
              "government": "the City of Osaka", "names": OSAKA_WARDS},
    "yokohama": {"name": "Yokohama", "police": "45", "pref": "14", "wards": (101, 118), "centre": [35.4437, 139.6380],
                 "pop_url": "https://www.city.yokohama.lg.jp/city-info/yokohamashi/tokei-chosa/portal/jinko/maitsuki/suii.files/t020400.xlsx",
                 "pop_kind": "monthly", "pop_when": "the latest month of 2026",
                 "pop_page": "https://www.city.yokohama.lg.jp/city-info/yokohamashi/tokei-chosa/portal/jinko/maitsuki/suii.html",
                 "government": "the City of Yokohama", "names": YOKOHAMA_WARDS},
    "nagoya": {"name": "Nagoya", "police": "54", "pref": "23", "wards": (101, 116), "centre": [35.1815, 136.9066], "crs": 6675,
               "pop_url": "https://www.city.nagoya.jp/_res/projects/default_project/_page_/001/003/707/ca0010f_20261020.xlsx",
               "pop_kind": "wide", "pop_when": "the latest month",
               "pop_page": "https://www.city.nagoya.jp/shisei/toukei/1003703/1003706/1003707.html",
               "government": "the City of Nagoya", "names": NAGOYA_WARDS},
    # the rest use the 2025 Census (basic tabulation, table 1-1, every municipality and ward), from e-Stat
    "sapporo": {"name": "Sapporo", "police": "10", "pref": "01", "wards": (101, 110), "centre": [43.0618, 141.3545], "crs": 6680,
               "pop_kind": "census", "city_code": "01100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Sapporo"},
    "sendai": {"name": "Sendai", "police": "22", "pref": "04", "wards": (101, 105), "centre": [38.2682, 140.8694], "crs": 6678,
               "pop_kind": "census", "city_code": "04100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Sendai"},
    "kawasaki": {"name": "Kawasaki", "police": "45", "pref": "14", "wards": (131, 137), "centre": [35.5308, 139.703], "crs": 6677,
               "pop_kind": "census", "city_code": "14130", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Kawasaki"},
    "kyoto": {"name": "Kyoto", "police": "61", "pref": "26", "wards": (101, 111), "centre": [35.0116, 135.7681], "crs": 6674,
               "pop_kind": "census", "city_code": "26100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Kyoto"},
    "kobe": {"name": "Kobe", "police": "63", "pref": "28", "wards": (101, 111), "centre": [34.6901, 135.1955], "crs": 6673,
               "pop_kind": "census", "city_code": "28100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Kobe"},
    "hiroshima": {"name": "Hiroshima", "police": "73", "pref": "34", "wards": (101, 108), "centre": [34.3853, 132.4553], "crs": 6671,
               "pop_kind": "census", "city_code": "34100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Hiroshima"},
    "fukuoka": {"name": "Fukuoka", "police": "90", "pref": "40", "wards": (131, 137), "centre": [33.5902, 130.4017], "crs": 6670,
               "pop_kind": "census", "city_code": "40130", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Fukuoka"},
    "saitama": {"name": "Saitama", "police": "43", "pref": "11", "wards": (101, 110), "centre": [35.8617, 139.6455], "crs": 6677,
               "pop_kind": "census", "city_code": "11100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Saitama"},
    "chiba": {"name": "Chiba", "police": "44", "pref": "12", "wards": (101, 106), "centre": [35.6073, 140.1063], "crs": 6677,
               "pop_kind": "census", "city_code": "12100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Chiba"},
    "sagamihara": {"name": "Sagamihara", "police": "45", "pref": "14", "wards": (151, 153), "centre": [35.5711, 139.3733], "crs": 6677,
               "pop_kind": "census", "city_code": "14150", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Sagamihara"},
    "niigata": {"name": "Niigata", "police": "46", "pref": "15", "wards": (101, 108), "centre": [37.9161, 139.0364], "crs": 6676,
               "pop_kind": "census", "city_code": "15100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Niigata"},
    "shizuoka": {"name": "Shizuoka", "police": "49", "pref": "22", "wards": (101, 103), "centre": [34.9756, 138.3828], "crs": 6676,
               "pop_kind": "census", "city_code": "22100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Shizuoka"},
    "okayama": {"name": "Okayama", "police": "72", "pref": "33", "wards": (101, 104), "centre": [34.6551, 133.9195], "crs": 6673,
               "pop_kind": "census", "city_code": "33100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Okayama"},
    "kitakyushu": {"name": "Kitakyushu", "police": "90", "pref": "40", "wards": (101, 109), "centre": [33.8834, 130.8752], "crs": 6670,
               "pop_kind": "census", "city_code": "40100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Kitakyushu"},
    "kumamoto": {"name": "Kumamoto", "police": "93", "pref": "43", "wards": (101, 105), "centre": [32.8031, 130.7079], "crs": 6670,
               "pop_kind": "census", "city_code": "43100", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Kumamoto"},
    "sakai": {"name": "Sakai", "police": "62", "pref": "27", "wards": (141, 147), "centre": [34.5733, 135.483], "crs": 6674,
               "pop_kind": "census", "city_code": "27140", "pop_url": CENSUS, "pop_when": "1 October 2025 (Census)",
               "pop_page": "https://www.stat.go.jp/data/kokusei/2025/kekka.html", "government": "the City of Sakai"},
}


def city_rows() -> pd.DataFrame:
    f = SHARED / "honhyo_city_wards.csv"
    if not f.exists():
        SHARED.mkdir(parents=True, exist_ok=True)
        frames = []
        for y in range(START, LAST + 1):
            r = requests.get(NPA.format(y=y), headers=BROWSER, timeout=900)
            r.raise_for_status()
            d = pd.read_csv(io.BytesIO(r.content), encoding="cp932", dtype=str)
            d.columns = [c.replace("\u3000", " ").strip() for c in d.columns]
            m = pd.to_numeric(d["市区町村コード"], errors="coerce")
            frames.append(d[d["都道府県コード"].str.strip().isin(POLICE) & m.between(100, 199)])
        pd.concat(frames).to_csv(f, index=False)
    return pd.read_csv(f, dtype=str)


def casualties(d: pd.DataFrame, pref: str) -> pd.DataFrame:
    col = lambda key: next(c for c in d.columns if c.replace(" ", "").startswith(key))
    num = lambda c: pd.to_numeric(d[c], errors="coerce").fillna(0).astype(int)
    year, ward = num(col("発生日時年")), pref + d[col("市区町村コード")].str.strip().str.zfill(3)
    deaths, injured = num(col("死者数")), num(col("負傷者数"))
    ua, ub = kind(d[col("当事者種別（当事者A）")]), kind(d[col("当事者種別（当事者B）")])
    la, lb = num(col("人身損傷程度（当事者A）")), num(col("人身損傷程度（当事者B）"))
    rows = []
    for sev, level, total in (("fatal", 1, deaths), ("slight", 2, injured)):
        a_hit, b_hit = (la == level).astype(int), (lb == level).astype(int)
        rest = (total - a_hit - b_hit).clip(lower=0)
        for who, n in ((ua, a_hit), (ub, b_hit), (ua, rest)):
            part = pd.DataFrame({"year": year, "id": ward, "road_user": who, sev: n})
            rows.append(part[part[sev] > 0])
    p = pd.concat(rows, ignore_index=True)
    for s in SEVERITIES:
        if s not in p:
            p[s] = 0
    p[SEVERITIES] = p[SEVERITIES].fillna(0)
    return p[p.year.between(START, LAST)]


def wards(raw, cfg: dict) -> gpd.GeoDataFrame:
    z = raw / f"n03_{cfg['pref']}.zip"
    if not z.exists():
        r = requests.get(N03.format(pref=cfg["pref"]), headers=BROWSER, timeout=600)
        r.raise_for_status()
        z.write_bytes(r.content)
    with zipfile.ZipFile(z) as f:
        name = next(n for n in f.namelist() if n.endswith(".geojson"))
        g = gpd.read_file(io.BytesIO(f.read(name)))
    lo, hi = cfg["wards"]
    g = g[pd.to_numeric(g["N03_007"], errors="coerce").between(int(cfg["pref"]) * 1000 + lo, int(cfg["pref"]) * 1000 + hi)]
    g = g.dissolve(by="N03_007", aggfunc="first").reset_index()
    g["id"], g["name"] = g["N03_007"].astype(str), g["N03_005"].fillna(g.get("N03_004"))
    return g.to_crs(cfg.get("crs") or (6674 if cfg["pref"] in ("27", "28", "26") else 6677))


def residents(raw, cfg: dict) -> tuple[pd.Series, int]:
    f = SHARED / "census2025_t1-1.xlsx" if cfg.get("pop_kind") == "census" else raw / "population.xlsx"
    if not f.exists():
        r = requests.get(cfg["pop_url"], headers=BROWSER, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    if cfg.get("pop_kind") == "monthly":
        return monthly(f, cfg)
    if cfg.get("pop_kind") == "wide":
        return wide(f, cfg)
    if cfg.get("pop_kind") == "census":
        return census(f, cfg)
    d = pd.read_excel(f, header=None)
    out, total = {}, None
    for _, r in d.iterrows():
        name = str(r[0]).strip().replace("\u3000", "")
        val = pd.to_numeric(r[1], errors="coerce")
        if pd.isna(val):
            continue
        if name == "総数" and total is None:
            total = int(val)
        elif name in cfg["names"] and f"{cfg['pref']}{cfg['names'][name]:03d}" not in out:  # the first table is the population;
            out[f"{cfg['pref']}{cfg['names'][name]:03d}"] = int(val)                                # later ones are changes
    return pd.Series(out), total


def monthly(f, cfg: dict) -> tuple[pd.Series, int]:
    """A table of wards by month (total, men and women for each month, in blocks of six months, each under its own
    header row): the latest month with every ward filled in."""
    import calendar
    import unicodedata
    d = pd.read_excel(f, sheet_name=0, header=None)
    names = d[1].astype(str).str.strip().str.replace("\u3000", "", regex=False)
    heads = [i for i, n in names.items() if n == "行政区"] + [len(d)]
    months = {}
    for h, nxt in zip(heads, heads[1:]):
        rows = {n: i for i, n in names.iloc[h + 1:nxt].items() if n in cfg["names"] or n == "全市"}
        for c in range(2, d.shape[1]):
            m = re.search(r"令和(\d+)年(\d+)月", unicodedata.normalize("NFKC", str(d.at[h, c])))
            if not m:
                continue
            vals = pd.to_numeric(pd.Series({n: d.at[i, c] for n, i in rows.items()}), errors="coerce")
            if len(vals) == len(cfg["names"]) + 1 and vals.notna().all():
                months[(2018 + int(m.group(1)), int(m.group(2)))] = vals
    (year, month), vals = max(months.items())
    cfg["pop_when"] = f"1 {calendar.month_name[month]} {year}"  # the table counts residents on the first of each month
    out = {f"{cfg['pref']}{cfg['names'][n]:03d}": int(v) for n, v in vals.items() if n in cfg["names"]}
    return pd.Series(out), int(vals["全市"])


def wide(f, cfg: dict) -> tuple[pd.Series, int]:
    """Nagoya's layout: wards down the side, every month since 1998 across, in blocks (households, then population)."""
    import calendar
    import unicodedata
    d = pd.read_excel(f, sheet_name="区別世帯数と人口", header=None)
    top = next(i for i in range(6, len(d)) if "人口" in str(d.at[i, 0]))
    block = d.iloc[top:top + len(cfg["names"]) + 1]
    names = block[1].astype(str).str.strip()
    c = [c for c in range(2, d.shape[1]) if pd.to_numeric(block[c], errors="coerce").notna().all()][-1]
    vals = pd.Series(pd.to_numeric(block[c]).values, index=names.values)
    y = re.search(r"令和(\d+)年", unicodedata.normalize("NFKC", str(d.at[3, c])))
    m = re.search(r"(\d+)月", unicodedata.normalize("NFKC", str(d.at[4, c])))
    if y and m:
        cfg["pop_when"] = f"1 {calendar.month_name[int(m.group(1))]} {2018 + int(y.group(1))}"
    out = {f"{cfg['pref']}{cfg['names'][n]:03d}": int(v) for n, v in vals.items() if n in cfg["names"]}
    return pd.Series(out), int(vals["全市"])


def census(f, cfg: dict) -> tuple[pd.Series, int]:
    """The 2025 Census population of each ward (and the city), from the national table of every municipality."""
    d = pd.read_excel(f, sheet_name=0, header=None, dtype=str)
    code = d[2].astype(str).str.strip()
    d = d[code.str.fullmatch(r"\d{5}")].assign(code=code[code.str.fullmatch(r"\d{5}")])
    d = d[~d.code.duplicated()]
    pop = pd.to_numeric(d[7], errors="coerce")
    pop.index = d.code
    lo, hi = cfg["wards"]
    wards = pop[[c for c in pop.index if c[:2] == cfg["pref"] and lo <= int(c[2:]) <= hi]]
    # some cities keep an older code in the table (Sagamihara is 14209), so fall back to the sum of the wards
    total = int(pop[cfg["city_code"]]) if cfg["city_code"] in pop.index else int(wards.sum())
    return wards.astype(int), total


def build(slug: str) -> None:
    cfg = CITIES[slug]
    raw, _, web = dirs(slug)
    g = wards(raw, cfg)
    res, total = residents(raw, cfg)
    codes = sorted(g["id"])
    d = city_rows()
    lo, hi = cfg["wards"]
    d = d[(d["都道府県コード"].str.strip() == cfg["police"]) & pd.to_numeric(d["市区町村コード"], errors="coerce").between(lo, hi)]
    p = casualties(d, cfg["pref"])
    years = list(range(START, LAST + 1))
    counts = flat_counts(p, "id", codes, years, USERS, SEVS)
    w = estat.workday_areas(pd.Series([res.get(k, 0) for k in codes], index=codes))  # None without an e-Stat key
    data = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years, "users": USERS, "severities": SEVS, "values": None,
        "population": [{"key": "r", "label": "Residents", "per": 10_000, "year": 2026, "when": f"city population estimate, {cfg['pop_when']}"}]
                      + ([estat.WORKDAY_ENTRY] if w is not None else []),
        "traffic": [],
        "levels": [{"key": "wards", "label": "Wards", "file": "areas.geojson", "roads": {},
                    "areas": {k: {"pop": [int(res.get(k, 0))] + ([int(w[k])] if w is not None else []), "c": counts[k]} for k in codes}}],
        "extras": {},
    }
    write_json(web / "map.json", data)
    write_areas(g, web / "areas.geojson", "id", "name", tolerance=15)
    write_json(web / "summary.json", summarize(slug, p, years, USERS, total, 2026, ksi=False), pretty=True)
    write_json(web / "meta.json", meta(slug, cfg, years, len(codes), total), pretty=True)
    print(f"{cfg['name']}: {int(p.fatal.sum())} deaths within 24 hours and {int(p.slight.sum()):,} injured, {years[0]} to {years[-1]}; "
          f"deaths by user {p.groupby('road_user')['fatal'].sum().astype(int).to_dict()}; residents {total:,} ({int(res.sum()):,} in {len(res)} wards); "
          f"wards without population {[k for k in codes if k not in res.index]}")
    report(web)


def meta(slug: str, cfg: dict, years: list[int], n: int, pop: int) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": slug, "name": cfg["name"], "country": "Japan", "country_code": "JP", "nation": None,
        "centre": cfg["centre"],
        "boundary": {"description": f"{cfg['government'][0].upper() + cfg['government'][1:]}, mapped by its {n} wards",
                     "source": "MLIT, National Land Numerical Information: administrative areas (N03), 2024",
                     "url": "https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2024.html"},
        "population": {"value": pop, "year": 2026, "source": f"{cfg['government'][0].upper() + cfg['government'][1:]}, population estimate, {cfg['pop_when']}",
                       "url": cfg["pop_page"], "when": cfg["pop_when"]},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 24 hours of the accident", "fatal_days": 1,
            "serious": "Not available: Japan's open accident data don't separate serious from slight injuries",
            "slight": "Injured, needing treatment", "reported": "Injury accidents recorded by the prefectural police",
        },
        "severity_map": {"fatal": "死者数 (deaths within 24 hours)", "serious": "none", "slight": "負傷者数 (injured)"},
        "user_map": {"Pedestrian": "当事者種別 61", "Cyclist": "51, 52 (bicycles, including power-assisted)", "Motorcyclist": "31 to 36 (motorcycles and mopeds)",
                     "Bus passenger": "01 (large passenger vehicles)", "Car occupant": "02 to 07 (other passenger cars)",
                     "Other": "goods vehicles, e-scooters, trams, trains and others"},
        "comparable": {"ksi": None},
        "levels": [{"key": "wards", "label": "Wards", "count": n, "boundary": f"the {n} wards of {cfg['government']}"}],
        "match": "Accidents counted in the ward the police recorded (市区町村コード)",
        "sources": [
            {"name": "National Police Agency, 交通事故統計情報のオープンデータ (main table, honhyo), 2019 to 2025", "url": NPA_PAGE,
             "licence": "Public Data License (Japan), compatible with CC BY 4.0"},
            {"name": f"{cfg['government'][0].upper() + cfg['government'][1:]}, population estimate by ward", "url": cfg["pop_page"], "licence": "Creative Commons Attribution 4.0"},
            {"name": "MLIT, National Land Numerical Information: administrative areas (N03)", "url": "https://nlftp.mlit.go.jp/ksj/", "licence": "Creative Commons Attribution 4.0"},
        ],
        "attribution": "National Police Agency, MLIT and the city government, licensed under CC BY 4.0 or compatible terms.",
        "caveats": [
            f"Deaths count only if they happen within 24 hours of the accident, so {cfg['name']}'s figures run below those of cities that count 30 days.",
            f"Japan's open data don't separate serious from slight injuries, so every injury is counted as slight and {cfg['name']} isn't compared on serious injuries.",
            "Each casualty goes to a road user from the accident's first two parties; further casualties, mostly passengers, go to the first party's vehicle.",
            "There are no citywide traffic counts on the same basis, so the map has residents only.",
        ],
    }


if __name__ == "__main__":
    for s in sys.argv[1:] or list(CITIES):
        build(s)
