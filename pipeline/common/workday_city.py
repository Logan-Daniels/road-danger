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


BE = {"brussels": "04000", "antwerp": "11002", "ghent": "44021", "charleroi": "52011", "liege": "62063"}  # INS codes (Brussels: the region)
BE_URL = "https://statbel.fgov.be/sites/default/files/files/documents/Census2021/T01_BE_LPW_REFNIS_07JAN25_FR.xlsx"
BE_SOURCE = {"name": "Statbel, Census 2021, T01_BE_LPW_REFNIS: employed population by municipality of residence and place of work",
             "url": "https://statbel.fgov.be/fr/themes/census/marche-du-travail/caracteristiques-de-lemploi", "licence": "Statbel open data licence (CC BY 4.0)"}


@functools.cache
def _be_matrix() -> "pd.DataFrame":
    f = ROOT / "data" / "raw" / "be_census" / "T01_BE_LPW_REFNIS.xlsx"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(BE_URL, headers=BROWSER, timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    d = pd.read_excel(f, header=None, dtype=str)
    cols = [str(c).strip() if str(c) != "nan" else "TOTAL" for c in d.iloc[5].tolist()]
    m = d.iloc[8:].copy()
    m.index = m[0].astype(str).str.strip()
    m = m.iloc[:, 2:]
    m.columns = cols[2:]
    return m.apply(pd.to_numeric, errors="coerce")


def _be(ins: str) -> float:
    """Belgian residents coming in to work, minus residents leaving (for elsewhere in Belgium or abroad), 1 January 2021.
    Places of work known only to a province or region, or unknown, count as staying; people living abroad aren't in
    a Belgian census, so commuters from France, the Netherlands or Luxembourg are missing."""
    m = _be_matrix()
    row = m.loc[ins]
    within = row[ins]
    unknown = row["BE_UNK"] + row[[c for c in m.columns if c.endswith("_ZZZZZ")]].sum()
    out = row["01000"] - within - unknown + row["FOR"]
    inn = m.loc["01000", ins] - within
    return float(inn - out)


SI = {"ljubljana": "061"}
SI_API = "https://pxweb.stat.si/SiStatData/api/v1/sl/Data/0723420S.px"
SI_SOURCE = {"name": "Statistical Office of the Republic of Slovenia, SiStat 0723420S: employed persons (excluding farmers) by municipality of residence and of work",
             "url": "https://pxweb.stat.si/SiStat/sl/Podatki/0723420S", "licence": "Free to use with the source named (SURS)"}


@functools.cache
def _si(code: str) -> tuple[float, int]:
    """Employed people working in the municipality minus those living there (register counts, latest year)."""
    f = ROOT / "data" / "raw" / "si" / f"0723420S_{code}.json"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        meta = requests.get(SI_API, timeout=60).json()
        year = next(v for v in meta["variables"] if v["code"] == "LETO")["values"][-1]
        sel = lambda c, v: {"code": c, "selection": {"filter": "item", "values": v}}
        r = requests.post(SI_API, timeout=120, json={"query": [sel("OBČINE", [code]), sel("SPOL", ["0"]), sel("LETO", [year]), sel("MERITVE", ["1", "2"])],
                                                    "response": {"format": "json"}})
        r.raise_for_status()
        f.write_text(json.dumps(r.json(), ensure_ascii=False))
    d = json.loads(f.read_text())
    v = {row["key"][-1]: float(row["values"][0]) for row in d["data"]}
    return v["2"] - v["1"], int(d["data"][0]["key"][2])


AT = {"vienna": "90001"}
AT_URL = "https://www.statistik.at/blickgem/ae2/g{code}.pdf"
AT_SOURCE = {"name": "Statistik Austria, Abgestimmte Erwerbsstatistik: Erwerbs- und Schulpendler:innen (municipal results)",
             "url": "https://www.statistik.at/blickgem/ae2/g90001.pdf", "licence": "Free to reproduce with the source named (STATISTIK AUSTRIA)"}


def _firsts(text: str) -> list[int]:
    """The possible first numbers on a line like '938 544 261 377' (spaces separate thousands and columns alike)."""
    t = text.split()
    return [int("".join(t[:k])) for k in range(1, len(t) + 1) if len(t[0]) <= 3 and all(len(x) == 3 for x in t[1:k])]


@functools.cache
def _at(code: str) -> tuple[float, int]:
    """Employed people working in the municipality minus those living there, from its commuter page; the split of each
    line into workers and students is the one where residents, minus out-commuters, plus in-commuters gives workers."""
    import itertools
    import re
    from pypdf import PdfReader
    f = ROOT / "data" / "raw" / "at" / f"g{code}.pdf"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(AT_URL.format(code=code), headers=BROWSER, timeout=120)
        r.raise_for_status()
        f.write_bytes(r.content)
    text = "\n".join(p.extract_text() or "" for p in PdfReader(f).pages)
    line = lambda label: re.search(rf"{label}\s+([\d ]+)", text).group(1).strip()
    home, out, inn, work = (_firsts(line(x)) for x in (r"am Wohnort", r"Auspendler:innen", r"Einpendler:innen", r"am Arbeitsort / Schulort"))
    # the thousands alone also fit (938 - 111 + 284 = 1,111), since the sum holds to the nearest thousand, so the
    # longest reading that fits is the full number
    fits = [(h, w) for h, o, i, w in itertools.product(home, out, inn, work) if h - o + i == w]
    assert fits, f"{f.name}: no reading of the table adds up"
    h, w = max(fits)
    year = int(re.search(r"Abgestimmte Erwerbsstatistik (\d{4}) mit Stichtag", text).group(1))
    return float(w - h), year


IT = {"milan": ("015", "146", 1_242_123), "bologna": ("037", "006", 371_337)}  # province, municipality, 2011 census legal population
IT_URL = "https://www.istat.it/storage/cartografia/matrici_pendolarismo/matrici_pendolarismo_2011.zip"
IT_SOURCE = {"name": "Istat, 15th Population Census 2011, commuting matrix (matrice del pendolarismo 2011) and legal population",
             "url": "https://www.istat.it/notizia/matrici-di-contiguita-distanza-e-pendolarismo/", "licence": "Creative Commons Attribution 4.0"}


@functools.cache
def _it(prov: str, com: str) -> float:
    """Workers coming in minus residents working in another municipality or abroad, 9 October 2011, from the matrix's
    stratum totals (record type S): the weighted estimate for people in households, the count for people in institutions."""
    import zipfile
    d = ROOT / "data" / "raw" / "it_pend"
    cache = d / f"net_{prov}{com}.json"
    if cache.exists():
        return json.loads(cache.read_text())["net"]
    z = d / "matrici_pendolarismo_2011.zip"
    if not z.exists():
        d.mkdir(parents=True, exist_ok=True)
        r = requests.get(IT_URL, headers=BROWSER, timeout=900)
        r.raise_for_status()
        z.write_bytes(r.content)
    inn = out = 0.0
    with zipfile.ZipFile(z) as f, f.open(next(n for n in f.namelist() if n.endswith(".txt"))) as fh:
        for raw in fh:
            ln = raw.decode("latin-1")
            if ln[0] != "S" or ln[15] != "2":  # stratum totals, going to work
                continue
            est = ln[38:50].strip()
            n = float(est) if est and est != "ND" else float(ln[50:60].strip() or 0)
            home = ln[4:7] == prov and ln[8:11] == com
            work = ln[19:22] == prov and ln[23:26] == com
            if home and ln[17] in "23":
                out += n
            elif work and not home and ln[17] == "2":
                inn += n
    cache.write_text(json.dumps({"in": round(inn), "out": round(out), "net": inn - out}))
    return inn - out


EE = {"tallinn": "..Tallinn"}
EE_API = "https://andmed.stat.ee/api/v1/en/stat/rahvaloendus/rel2021/rahvastiku-majanduslik-aktiivsus/hoivatud-ja-tooranne/RL21163.px"
EE_SOURCE = {"name": "Statistics Estonia, 2021 Population and Housing Census, RL21163: employed persons by location of place of work and place of residence",
             "url": "https://andmed.stat.ee/en/stat/rahvaloendus__rel2021__rahvastiku-majanduslik-aktiivsus__hoivatud-ja-tooranne/RL21163", "licence": "Creative Commons Attribution 4.0"}


@functools.cache
def _ee(unit: str) -> float:
    """People working in Tallinn (the census's own column for it) minus its residents working elsewhere in Estonia or
    abroad, 31 December 2021 (a register count); places of work unknown count as staying."""
    f = ROOT / "data" / "raw" / "ee" / "RL21163_tallinn.json"
    meta = None
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        meta = requests.get(EE_API, timeout=60).json()
        code = lambda var, text: next(v for v in meta["variables"] if v["code"] == var)["values"][next(v for v in meta["variables"] if v["code"] == var)["valueTexts"].index(text)]
        sel = lambda var, vals: {"code": var, "selection": {"filter": "item", "values": vals}}
        r = requests.post(EE_API, timeout=120, json={"query": [sel("Sugu", [code("Sugu", "Males and females")]),
                                                              sel("Elukoht", [code("Elukoht", "Whole country"), code("Elukoht", unit)])],
                                                    "response": {"format": "json"}})
        r.raise_for_status()
        f.write_text(json.dumps({"meta": meta, "data": r.json()}, ensure_ascii=False))
    d = json.loads(f.read_text())
    meta, data = d["meta"], d["data"]
    texts = {v["code"]: dict(zip(v["values"], v["valueTexts"])) for v in meta["variables"]}
    cols = [c["code"] for c in data["columns"]]
    val = {}
    for row in data["data"]:
        k = dict(zip(cols, row["key"]))
        val[(texts["Elukoht"][k["Elukoht"]], texts["Töökoha asukoht"][k["Töökoha asukoht"]])] = float(row["values"][0])
    here = "..place of work in Tallinn"
    inn = val[("Whole country", here)] - val[(unit, here)]
    out = (val[(unit, "Location of place of work total")] - val[(unit, here)]
           - val[(unit, "Location of place of work in Estonia unknown")] - val[(unit, "Location of place of work unknown")])
    return inn - out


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
    if slug in EE:
        return {"ratio": round(1 + _ee(EE[slug]) / population, 3), "year": 2021, "source": EE_SOURCE,
                "when": "Statistics Estonia's 2021 Census, employed people by place of residence and of work (a register count, so lockdowns don't affect it)"}
    if slug in IT:
        prov, com, pop11 = IT[slug]
        return {"ratio": round(1 + _it(prov, com) / pop11, 3), "year": 2011, "source": IT_SOURCE,
                "when": "Istat's 2011 Census commuting matrix (the last before the pandemic)"}
    if slug in AT:
        net, year = _at(AT[slug])
        return {"ratio": round(1 + net / population, 3), "year": year, "source": AT_SOURCE,
                "when": f"Statistik Austria's employed people at home and at work, 31 October {year} (people commuting from abroad aren't counted)"}
    if slug in SI:
        net, year = _si(SI[slug])
        return {"ratio": round(1 + net / population, 3), "year": year, "source": SI_SOURCE,
                "when": f"the Statistical Office's employed people by municipality of residence and of work, {year} (farmers aren't counted)"}
    if slug in BE:
        return {"ratio": round(1 + _be(BE[slug]) / population, 3), "year": 2021, "source": BE_SOURCE,
                "when": "Statbel's 2021 Census, employed people by place of residence and of work (a register count, so lockdowns don't affect it; people commuting from abroad aren't counted)"}
    if slug in CH:
        return {"ratio": round(1 + _ch(CH[slug]) / population, 3), "year": 2018, "source": CH_SOURCE,
                "when": "the Federal Statistical Office's employed people by commune of residence and of work, 2018 (people commuting from abroad aren't counted)"}
    if slug in DE:
        return {"ratio": round(1 + _de(DE[slug]) / population, 3), "year": int(DE_PERIOD[:4]), "source": DE_SOURCE,
                "when": f"the Federal Employment Agency's commuters, June {DE_PERIOD[:4]} (employees paying social insurance only, about three workers in four)"}
    return None
