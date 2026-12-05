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

Germany (city-wide only): the Federal Employment Agency's municipal data on employees paying social insurance, by place
of residence and of work (Gemeindedaten, 30 June): residents, minus out-commuters, plus in-commuters. It leaves out civil
servants, the self-employed and marginal jobs (about one worker in four), so the net flow of workers is understated: a
partial source, allowed with a note.

Switzerland (city-wide only): the Federal Statistical Office's employed people by commune of residence and commune of
work (2018, before the pandemic), which leaves out people commuting from abroad (many in Geneva and Basel).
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


DE_PERIOD = "202506"
DE_URL = "https://statistik.arbeitsagentur.de/Statistikdaten/Detail/{p}/iiia6/beschaeftigung-sozbe-gemband/gemband-dlk-0-{p}-xlsx.xlsx"
DE = {"augsburg": "Augsburg", "berlin": "Berlin", "bielefeld": "Bielefeld", "bochum": "Bochum", "bonn": "Bonn", "braunschweig": "Braunschweig",
      "bremen": "Bremen", "chemnitz": "Chemnitz", "cologne": "Köln", "dortmund": "Dortmund", "dresden": "Dresden", "duisburg": "Duisburg",
      "dusseldorf": "Düsseldorf", "erfurt": "Erfurt", "essen": "Essen", "frankfurt": "Frankfurt am Main", "freiburg": "Freiburg im Breisgau",
      "gelsenkirchen": "Gelsenkirchen", "halle": "Halle (Saale)", "hamburg": "Hamburg", "hamm": "Hamm", "hanover": "Hannover", "herne": "Herne",
      "ingolstadt": "Ingolstadt", "karlsruhe": "Karlsruhe", "kassel": "Kassel", "kiel": "Kiel", "krefeld": "Krefeld", "leipzig": "Leipzig",
      "leverkusen": "Leverkusen", "lubeck": "Lübeck", "magdeburg": "Magdeburg", "mainz": "Mainz", "mannheim": "Mannheim",
      "monchengladbach": "Mönchengladbach", "mulheim": "Mülheim an der Ruhr", "munich": "München", "munster": "Münster", "nuremberg": "Nürnberg",
      "oberhausen": "Oberhausen", "rostock": "Rostock", "solingen": "Solingen", "stuttgart": "Stuttgart", "wiesbaden": "Wiesbaden",
      "wuppertal": "Wuppertal", "wurzburg": "Würzburg"}
DE_SOURCE = {"name": "Statistik der Bundesagentur für Arbeit, Gemeindedaten der sozialversicherungspflichtig Beschäftigten nach Wohn- und Arbeitsort",
             "url": "https://statistik.arbeitsagentur.de/DE/Navigation/Footer/Top-Produkte/Gemeindedaten-sozialversicherungspflichtig-Beschaeftigter-Nav.html",
             "licence": "Free to use with the source named (Statistik der Bundesagentur für Arbeit)"}


@functools.cache
def _de_table() -> "pd.DataFrame":
    f = ROOT / "data" / "raw" / "de_ba" / f"gemband-{DE_PERIOD}.xlsx"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(DE_URL.format(p=DE_PERIOD), headers=BROWSER, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    d = pd.read_excel(f, sheet_name="Gemeindedaten", header=None, dtype={0: str})
    d = d[d[0].astype(str).str.fullmatch(r"\d{8}")]  # municipalities (eight-digit keys), not districts
    return pd.DataFrame({"name": d[1].astype(str).str.strip().str.split(",").str[0].str.strip(), "ein": pd.to_numeric(d[12], errors="coerce"),
                         "aus": pd.to_numeric(d[13], errors="coerce"), "key": d[0].values})


def _de(name: str) -> float:
    t = _de_table()
    row = t[t.name == name]
    if len(row) > 1:  # a village with the same name (Hamm in the Eifel): take the independent city, whose key ends in 000
        row = row[row.key.str.endswith("000")]
    assert len(row) == 1, f"{name}: {len(row)} municipalities with that name in the Federal Employment Agency's table"
    return float(row.ein.iloc[0] - row.aus.iloc[0])


CH = {"zurich": 261, "bern": 351, "basel": 2701, "geneva": 6621, "winterthur": 230}  # BFS commune numbers
CH_URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/19004193/master"
CH_SOURCE = {"name": "Federal Statistical Office (BFS), Erwerbstätige nach Wohn- und Arbeitsgemeinde, 2018",
             "url": "https://www.bfs.admin.ch/asset/en/ts-x-11.04.04.05-2018", "licence": "Non-commercial use allowed with the source named (opendata.swiss terms: by ask)"}


@functools.cache
def _ch_table() -> "pd.DataFrame":
    f = ROOT / "data" / "raw" / "ch_pendler" / "pendler_2018.csv"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(CH_URL, headers=BROWSER, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    return pd.read_csv(f, sep=";", encoding="utf-8-sig")


def _ch(bfs: int) -> float:
    """People working in the commune (the table's work side) minus its employed residents (its residence side), 2018,
    the last year before the pandemic; each side lists every flow to or from the commune, small ones grouped."""
    d = _ch_table()
    return float(d[(d.PERSPECTIVE == "W") & (d.GEO_COMM_WORK == bfs)].VALUE.sum() - d[(d.PERSPECTIVE == "R") & (d.GEO_COMM_RESID == bfs)].VALUE.sum())


CA = {"toronto": "3520005", "montreal": "2466023", "ottawa": "3506008", "edmonton": "4811061"}  # census subdivisions
CA_FLOWS = ROOT / "data" / "raw" / "ca" / "2016" / "98-400-X2016325_English_CSV_data.csv"
CA_SOURCE = {"name": "Statistics Canada, 2016 Census, Commuting Flow from Geography of Residence to Geography of Work: Census Subdivisions (98-400-X2016325)",
             "url": "https://www150.statcan.gc.ca/n1/en/catalogue/98-400-X2016325", "licence": "Statistics Canada Open Licence"}


@functools.cache
def _ca_flows() -> "pd.DataFrame | None":
    # Statistics Canada's site refuses scripts, so the table is downloaded by hand (PROGRESS.md, Needs Logan)
    if not CA_FLOWS.exists():
        print(f"  {CA_FLOWS.name} isn't in data/raw/ca/2016/, so Canada keeps the 2021 Census's ratios")
        return None
    d = pd.read_csv(CA_FLOWS, dtype=str, encoding="utf-8-sig")
    return pd.DataFrame({"por": d["GEO_CODE (POR)"], "pow": d["GEO_CODE (POW)"],
                         "n": pd.to_numeric(d[next(c for c in d.columns if "Total - Sex" in c)], errors="coerce").fillna(0)})


def _ca(csd: str) -> tuple[float, float] | None:
    """Workers commuting in minus residents commuting out (employed people with a usual place of work, 2016), and the
    municipality's 2016 population."""
    d = _ca_flows()
    if d is None:
        return None
    from .canada import population_2016
    net = d[(d["pow"] == csd) & (d["por"] != csd)].n.sum() - d[(d["por"] == csd) & (d["pow"] != csd)].n.sum()
    return float(net), float(population_2016()[f"2021A0005{csd}"])


JP = {"sapporo": "01100", "sendai": "04100", "saitama": "11100", "chiba": "12100", "tokyo": "13100", "yokohama": "14100", "kawasaki": "14130",
      "sagamihara": "14150", "niigata": "15100", "shizuoka": "22100", "nagoya": "23100", "kyoto": "26100", "osaka": "27100", "sakai": "27140",
      "kobe": "28100", "okayama": "33100", "hiroshima": "34100", "kitakyushu": "40100", "fukuoka": "40130", "kumamoto": "43100"}  # 13100: the 23 wards


def override(slug: str, population: int) -> dict | None:
    """The city's ratio of workday population to residents from a source other than its map areas, or None."""
    if slug in AU:  # the whole city's 2016 ratio, as Britain's 2011 ratios are used; the map's areas add their 2016 commuting
        return _au(*AU[slug])
    if slug in NL:
        net, year = _nl(NL[slug])
        return {"ratio": round(1 + net / population, 3), "year": year, "source": NL_SOURCE,
                "when": f"Statistics Netherlands' employee jobs, December {year} (the self-employed aren't counted)"}
    if slug in JP:
        from . import estat
        if (ratio := estat.city_ratio(JP[slug])) is not None:
            return {"ratio": round(ratio, 3), "year": 2020, "source": estat.SOURCE, "when": "the 2020 Census's employed people by place of work"}
    if slug in CA and (got := _ca(CA[slug])):
        net, pop16 = got
        return {"ratio": round(1 + net / pop16, 3), "year": 2016, "source": CA_SOURCE,
                "when": "the 2016 Census's commuting between municipalities (the 2021 Census fell during a lockdown)"}
    if slug in CH:
        return {"ratio": round(1 + _ch(CH[slug]) / population, 3), "year": 2018, "source": CH_SOURCE,
                "when": "the Federal Statistical Office's employed people by commune of residence and of work, 2018 (people commuting from abroad aren't counted)"}
    if slug in DE:
        return {"ratio": round(1 + _de(DE[slug]) / population, 3), "year": int(DE_PERIOD[:4]), "source": DE_SOURCE,
                "when": f"the Federal Employment Agency's commuters, June {DE_PERIOD[:4]} (employees paying social insurance only, about three workers in four)"}
    return None
