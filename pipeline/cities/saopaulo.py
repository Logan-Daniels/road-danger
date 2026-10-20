"""São Paulo (the municipality) from the state's Infosiga records of everyone involved in crashes, 2015 onwards.
Headline figures only for now: the crashes are located, but there's no open population by district to map them against.

    .venv/bin/python -m pipeline.cities.saopaulo
"""
from __future__ import annotations

import zipfile

import numpy as np
import pandas as pd

from ..common.export import write_json
from ..common.fetch import fetch, get_json
from ..common.schema import SCHEMA_VERSION, USERS, dirs
from ..common.summary import summarize

SLUG, IBGE = "saopaulo", "3550308"
ZIP = "https://infosiga.detran.sp.gov.br/painel/download/file/dados_infosiga.zip"
IBGE_POP = "https://servicodados.ibge.gov.br/api/v3/agregados/4714/periodos/2022/variaveis/93"
MODES = {"PEDESTRE": "Pedestrian", "BICICLETA": "Cyclist", "MOTOCICLETA": "Motorcyclist", "AUTOMOVEL": "Car occupant", "ONIBUS": "Bus passenger"}


def main() -> None:
    raw, _, web = dirs(SLUG)
    z = fetch(ZIP, raw / "dados_infosiga.zip")
    parts = []
    with zipfile.ZipFile(z) as f:
        for name in sorted(n for n in f.namelist() if n.startswith("pessoas_")):
            for ch in pd.read_csv(f.open(name), sep=";", encoding="latin-1", dtype=str, chunksize=500_000,
                                  usecols=["cod_ibge", "ano_sinistro", "gravidade_lesao", "modo_transporte_vitima", "tempo_sinistro_obito"]):
                parts.append(ch[ch["cod_ibge"].str.strip() == IBGE])
    p = pd.concat(parts, ignore_index=True)
    g = p["gravidade_lesao"].fillna("").str.strip().str.upper()
    p["fatal"], p["serious"], p["slight"] = (g == "FATAL").astype(float), (g == "GRAVE").astype(float), (g == "LEVE").astype(float)
    p = p[p[["fatal", "serious", "slight"]].sum(axis=1) > 0].copy()
    p["year"] = pd.to_numeric(p["ano_sinistro"], errors="coerce")
    p["road_user"] = p["modo_transporte_vitima"].fillna("").str.strip().str.upper().map(MODES).fillna("Other")
    days = pd.to_numeric(p.loc[p["fatal"] > 0, "tempo_sinistro_obito"], errors="coerce")
    counts = p.groupby("year")["fatal"].sum()
    last = int(counts.index.max()) - 1  # the latest year is still in progress
    years = list(range(2015, last + 1))
    p = p[p["year"].isin(years)]
    d = get_json(IBGE_POP, {"localidades": f"N6[{IBGE}]"})
    pop = int(d[0]["resultados"][0]["series"][0]["serie"]["2022"])
    write_json(web / "summary.json", summarize(SLUG, p, years, USERS, pop, 2022, ksi=True), pretty=True)
    write_json(web / "meta.json", meta(years, pop, int(np.nanmax(days)) if len(days) else None), pretty=True)
    print(f"São Paulo: deaths by year {p.groupby('year')['fatal'].sum().astype(int).to_dict()}; serious {int(p['serious'].sum())}; "
          f"longest time from crash to death {np.nanmax(days) if len(days) else None} days; 2022 Census population {pop:,}")


def meta(years: list[int], pop: int, max_days: int | None) -> dict:
    return {
        "schema": SCHEMA_VERSION, "slug": SLUG, "name": "São Paulo", "country": "Brazil", "country_code": "BR", "nation": "São Paulo state",
        "centre": [-23.5505, -46.6333],
        "boundary": {"description": "The municipality of São Paulo (IBGE code 3550308)", "source": "IBGE municipal boundaries, as used by Infosiga SP",
                     "url": "https://www.ibge.gov.br/"},
        "population": {"value": pop, "year": 2022, "source": "IBGE, 2022 Census (table 4714), municipality of São Paulo",
                       "url": "https://sidra.ibge.gov.br/tabela/4714"},
        "years": [years[0], years[-1]],
        "definitions": {
            "fatal": "Died within 30 days of the crash, as Infosiga SP counts deaths", "fatal_days": 30,
            "serious": "Serious injury (grave), as recorded by the police or health services", "slight": "Minor injury (leve)",
            "reported": "Crashes with victims in the municipality of São Paulo recorded in Infosiga SP (police, health and traffic agency records)",
        },
        "severity_map": {"fatal": "gravidade_lesao FATAL", "serious": "GRAVE", "slight": "LEVE"},
        "user_map": {"Pedestrian": "PEDESTRE", "Cyclist": "BICICLETA", "Motorcyclist": "MOTOCICLETA", "Car occupant": "AUTOMOVEL",
                     "Bus passenger": "ONIBUS", "Other": "trucks, other vehicles and unknown"},
        "comparable": {"ksi": None},
        "sources": [
            {"name": "Detran-SP, Infosiga SP: people, crashes and vehicles", "url": "https://dadosabertos.sp.gov.br/dataset/sinistros-infosiga",
             "licence": "Creative Commons Attribution 4.0"},
            {"name": "IBGE, 2022 Census population, through the IBGE aggregates API", "url": "https://servicodados.ibge.gov.br/api/docs/agregados",
             "licence": "IBGE open data terms"},
        ],
        "attribution": "Detran-SP, Infosiga SP (CC BY 4.0); IBGE.",
        "caveats": [
            "São Paulo appears in the comparison without a map for now: its crashes are located, but there's no open population by district to measure them against.",
            *([f"The longest time from crash to death in the records is {max_days} days."] if max_days else []),
        ],
    }


if __name__ == "__main__":
    main()
