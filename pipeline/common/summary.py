"""City-level yearly totals for the comparison view (summary.json)."""
from __future__ import annotations

import pandas as pd

from .schema import SCHEMA_VERSION


def summarize(slug: str, cas: pd.DataFrame, years: list[int], users: list[str], population: int,
              population_year: int, ksi: bool, recent: int = 5) -> dict:
    """Deaths (and KSI, where the city's definitions allow comparing it) by year, per 100,000 residents.

    `cas` has one row per casualty with columns "year", "road_user", "fatal" and, if `ksi`, "serious".
    Rates use the one population figure in meta.json for every year (see DECISIONS.md)."""
    cols = ["fatal"] + (["serious"] if ksi else [])
    by = cas.groupby("year")[cols].sum().reindex(years, fill_value=0)
    deaths, p = by["fatal"], population / 1e5
    window = years[-recent:]
    du = (cas.groupby(["road_user", "year"])["fatal"].sum().unstack(fill_value=0)
          .reindex(index=users, columns=years, fill_value=0))
    share = du[window].sum(axis=1)
    share = share / share.sum() * 100 if share.sum() > 0 else share * 0
    out = {
        "schema": SCHEMA_VERSION, "slug": slug, "years": years,
        "population": {"value": int(population), "year": int(population_year) if population_year else None},
        "deaths": deaths.round(2).tolist(),
        "deaths_per_100k": (deaths / p).round(3).tolist(),
        "deaths_by_user": {u: du.loc[u].round(2).tolist() for u in users},
        "recent": {"years": [window[0], window[-1]], "deaths": round(float(deaths[window].mean()), 1),
                   "deaths_per_100k": round(float(deaths[window].mean() / p), 2)},
        "death_shares": {"years": [window[0], window[-1]], **{u: round(float(share[u]), 1) for u in users}},
    }
    if ksi:
        k = by["fatal"] + by["serious"]
        out["ksi"] = k.round(1).tolist()
        out["ksi_per_100k"] = (k / p).round(2).tolist()
        out["recent"]["ksi"] = round(float(k[window].mean()), 1)
        out["recent"]["ksi_per_100k"] = round(float(k[window].mean() / p), 1)
    return out
