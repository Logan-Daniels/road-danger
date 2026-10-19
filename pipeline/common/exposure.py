"""Exposure maths shared by every city: traffic from count points, rates, matched years and shrinkage."""
from __future__ import annotations

import numpy as np

KM_PER_MILE = 1.609344
DAYS = 365


def aadf_to_mkm(aadf, length_km, days: int = DAYS):
    """Annual average daily flow on a link times the link's length: million kilometres travelled a year."""
    return np.asarray(aadf, float) * np.asarray(length_km, float) * days / 1e6


def per(count, exposure, scale: float):
    """count / exposure x scale, NaN where there's no exposure (per 10,000 people: scale=1e4)."""
    count, exposure = np.asarray(count, float), np.asarray(exposure, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(exposure > 0, count / exposure * scale, np.nan)


def matched_years(counts_by_year, exposure_by_year) -> tuple[float, float, int]:
    """Casualties and exposure summed over only the years in which an area had counted exposure.

    Without this, an area counted in some years and not others would mix casualties from uncounted
    years into its rate. Returns (casualties, exposure, number of years counted)."""
    c, e = np.asarray(counts_by_year, float), np.asarray(exposure_by_year, float)
    ok = e > 0
    return float(c[ok].sum()), float(e[ok].sum()), int(ok.sum())


def eb_rates(counts, exposure, scale: float = 1.0) -> np.ndarray:
    """Empirical Bayes (gamma-Poisson) rates, so short or quiet links don't top a ranking by chance.

    Each unit's raw rate is pulled toward the pooled rate in proportion to how little exposure it has.
    Method of moments after Marshall (1991): the prior mean is the pooled rate and the prior variance is
    the spread of raw rates beyond what Poisson noise alone would produce."""
    y, e = np.asarray(counts, float), np.asarray(exposure, float)
    ok = e > 0
    m = y[ok].sum() / e[ok].sum()
    raw = y[ok] / e[ok]
    s2 = np.sum(e[ok] * (raw - m) ** 2) / e[ok].sum()
    v = max(s2 - m / e[ok].mean(), 1e-12)  # variance of the true rates between units
    alpha, beta = m * m / v, m / v          # gamma prior with mean m and variance v
    return np.where(ok, (y + alpha) / (e + beta) * scale, np.nan)
