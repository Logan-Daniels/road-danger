"""A standing data audit of every city on the site, run after every export (after pipeline.index, before sync_site).

    .venv/bin/python -m pipeline.audit            # every city in cities.json; writes data/web/audit.json
    .venv/bin/python -m pipeline.audit london     # one city, printed only

It looks for the kinds of mistake a builder can make without failing (validate.py checks the files' shapes):

1. Workday population: the city's ratio of workday population to residents outside a plausible range, and areas whose
   workday population is negative or zero where people live.
2. Rates: a city's deaths per 100,000 (on its default denominator) far from the median city in its own country,
   by more than chance would explain.
3. Years: a year with far fewer casualties than the city's others (a gap in the records), or a last year well below the
   three before it (a partial or provisional year).
4. Placing: the deaths on the map against the city's headline deaths over the same years. Too few means records fell
   outside the areas or had no location; too many means the map covers more than the headline's boundary.
5. Mapping: every road user and severity on the map has an entry in meta.json's user_map and severity_map, in the
   schema's order, and "Other" doesn't hold an outsized share of deaths (a sign of unmapped categories).

Findings that are explained (a city whose council area is only its downtown, say) are listed in KNOWN with the reason,
so they are reported but don't count as flags. The script prints every finding, writes data/web/audit.json, and exits
with 1 if anything unexplained is flagged. It warns rather than blocks: decide, then fix the builder or add to KNOWN
(and DECISIONS.md).
"""
from __future__ import annotations

import json
import math
import statistics
import sys

from .common.export import write_json
from .common.schema import SEVERITIES, USERS, WEB

RATIO = (0.85, 1.75)      # plausible workday population to residents, city-wide
COUNTRY_FACTOR = 2.5      # a rate this many times above or below its country's median city is checked against chance
GAP = 0.5                 # a year with under half the median of the city's other years' casualties
LAST = 0.6                # a last year under 60% of the mean of the three before it
PLACED = (0.85, 1.15)     # map deaths over headline deaths, same years
OTHER_SHARE = 25          # percent of deaths in "Other"

# Explained findings: (slug, check) -> reason. Each is in DECISIONS.md too.
KNOWN = {
    ("sydney", "workday_ratio"): "The City of Sydney is the central business district's council only (about 250,000 residents), so its workday population is far above its residents.",
    ("melbourne", "workday_ratio"): "The City of Melbourne is the central business district's council only (about 180,000 residents), so its workday population is far above its residents.",
    ("boston", "rate_vs_country"): "Checked: the deaths are the City's own Vision Zero count of people killed. Boston is dense, walkable and has few through highways for its size, and is known for low road death rates among US cities.",
    ("nashville", "rate_vs_country"): "Checked: Nashville is the consolidated Metro Nashville-Davidson County, about 1,300 km2 with interstates and rural roads inside its limits, in a state with one of the highest road death rates in the US.",
    ("brussels", "rate_vs_country"): "Checked: the Brussels-Capital Region is entirely urban, while Belgium's other cities here take in outskirts and ring roads; its totals are Statbel's people killed.",
    ("dc", "last_year_deaths"): "Checked: 23 deaths in 2025 against the 25 the District reported, down from 52 in 2024.",
    ("okayama", "last_year_deaths"): "Small numbers: 9 deaths in 2025, while its injuries (2,342) were in line with the years before, so the year is complete.",
    ("saopaulo", "year_gap"): "Infosiga records deaths alone for 2015 to 2018 and injuries from 2019; São Paulo's caveats say so.",
    ("denver", "user_break"): "From 2022 Denver's records follow a new crash form that no longer marks pedestrians or cyclists, so road users from 2022 count as Other (in its caveats).",
    ("buenos-aires", "user_break"): "In 2019 most of Buenos Aires's records don't say who was hurt, so nearly everyone counts under Other that year (in its caveats).",
    ("dc", "user_break"): "DC's records mark few cyclists before 2012 and add a group for other road users in 2021 (in its caveats).",
    ("tallinn", "user_break"): "Tallinn's records mark light electric vehicles only from 2021 (in its caveats).",
    ("saopaulo", "user_break"): "Infosiga records deaths alone for 2015 to 2018, so its road users' injuries start in 2019 (in its caveats).",
    ("almere", "workday_ratio"): "Almere is a new town built largely for people who commute to Amsterdam and Utrecht, so far more of its residents work elsewhere than people come in (0.84).",
    ("stoke", "year_gap"): "A gap in the police records for 2021 to 2023 (2022 about a third of 2024's injuries), noted in Stoke-on-Trent's caveats.",
}


def poisson_p(observed: float, expected: float) -> float:
    """Two-sided p-value for an observed count against a Poisson expectation (normal approximation with continuity)."""
    if expected <= 0:
        return 1.0
    z = (abs(observed - expected) - 0.5) / math.sqrt(expected)
    return math.erfc(max(z, 0) / math.sqrt(2))


def load(slug: str, name: str):
    p = WEB / slug / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def default_rate(c: dict) -> float:
    return c["recent"]["deaths_per_100k_w"] if c.get("denom") == "w" else c["recent"]["deaths_per_100k"]


def ordered_subset(items: list, allowed: list) -> bool:
    pos = [allowed.index(x) for x in items if x in allowed]
    return len(pos) == len(items) and pos == sorted(pos)


def check_city(c: dict) -> tuple[list[dict], dict]:
    """Every check that needs only this city's files. Returns findings and a few measures kept for the page."""
    slug, found, info = c["slug"], [], {}
    add = lambda check, msg: found.append({"check": check, "msg": msg})
    meta, s, m = load(slug, "meta.json"), load(slug, "summary.json"), load(slug, "map.json")

    # 1. Workday population
    wd = c.get("workday")
    if not wd and not c.get("workday_note"):
        add("workday_missing", "no workday population, and no note saying why (data/workday_missing.json)")
    if wd:
        info["workday_ratio"] = wd["ratio"]
        if not RATIO[0] <= wd["ratio"] <= RATIO[1]:
            add("workday_ratio", f"workday population is {wd['ratio']:.2f} times residents (plausible: {RATIO[0]} to {RATIO[1]})")
    if m:
        keys = [p["key"] for p in m["population"]]
        if "w" in keys:
            iw, ir = keys.index("w"), keys.index("r") if "r" in keys else None
            for lv in m["levels"]:
                neg = sorted(i for i, a in lv["areas"].items() if a["pop"][iw] < 0)
                empty = sorted(i for i, a in lv["areas"].items() if a["pop"][iw] == 0 and ir is not None and a["pop"][ir] >= 100)
                if neg:
                    add("workday_negative", f"{lv['key']}: {len(neg)} areas with a negative workday population ({', '.join(neg[:5])})")
                if empty:
                    add("workday_empty", f"{lv['key']}: {len(empty)} areas with residents but no workday population ({', '.join(empty[:5])})")

    # 3. Years: gaps in the map's records, a short last year, years without deaths
    years, deaths = s["years"], s["deaths"]
    if m and m["levels"]:
        Y, NU, NS = m["years"], len(m["users"]), len(m["severities"])
        total, fatal = [0.0] * len(Y), [0.0] * len(Y)
        fi = m["severities"].index("fatal") if "fatal" in m["severities"] else None
        for a in m["levels"][0]["areas"].values():
            arr = a["c"]
            for y in range(len(Y)):
                block = arr[y * NU * NS:(y + 1) * NU * NS]
                total[y] += sum(block)
                if fi is not None:
                    fatal[y] += sum(block[u * NS + fi] for u in range(NU))
        for i, y in enumerate(Y):
            # against the years around it (three either side), so a long decline or a lasting change in reporting
            # isn't mistaken for a gap; a gap is a year far below its neighbours
            near = [total[j] for j in range(max(0, i - 3), min(len(Y), i + 4)) if j != i]
            med = statistics.median(near) if near else 0
            if med >= 50 and total[i] < GAP * med:
                add("year_gap", f"{y}: {total[i]:,.0f} casualties on the map against a median of {med:,.0f} in the years around it")
        # a road user whose casualties stop or collapse in some years: usually a change in how the source records them
        byu = [[0.0] * len(Y) for _ in range(NU)]
        for a in m["levels"][0]["areas"].values():
            for y in range(len(Y)):
                for u in range(NU):
                    byu[u][y] += sum(a["c"][(y * NU + u) * NS:(y * NU + u + 1) * NS])
        for u, series in enumerate(byu):
            for i, y in enumerate(Y):
                near = [series[j] for j in range(max(0, i - 3), min(len(Y), i + 4)) if j != i]
                med = statistics.median(near) if near else 0
                if med >= 30 and series[i] < 0.2 * med:
                    add("user_break", f"{m['users'][u]}: {series[i]:,.0f} casualties on the map in {y} against a median of {med:,.0f} in the years around it")
                    break
        if len(Y) >= 4:
            before = sum(total[-4:-1]) / 3
            if before >= 50 and total[-1] < LAST * before:
                add("last_year", f"{Y[-1]}: {total[-1]:,.0f} casualties on the map against {before:,.0f} a year in the three years before")
        # 4. Placing: the map's deaths against the headline's, over the years both cover
        both = [y for y in Y if y in years]
        if fi is not None and both:
            mapped = sum(fatal[Y.index(y)] for y in both)
            head = sum(deaths[years.index(y)] for y in both)
            if head >= 20:
                info["placed"] = round(mapped / head, 3)
                # a map of collisions holds fatal collisions against people killed, and some collisions kill more than one
                lo = PLACED[0] - 0.1 if m.get("unit") == "collisions" else PLACED[0]
                if not lo <= mapped / head <= PLACED[1]:
                    add("placing", f"the map holds {mapped / head:.0%} of the headline's deaths, {both[0]} to {both[-1]} "
                                   f"({mapped:,.0f} against {head:,.0f})")
    med_d = statistics.median(deaths) if deaths else 0
    zero = [y for y, d in zip(years, deaths) if d == 0]
    if med_d >= 5 and zero:
        add("year_no_deaths", f"no deaths recorded in {', '.join(map(str, zero))}, against a median of {med_d:.0f} a year")
    if len(deaths) >= 4 and sum(deaths[-4:-1]) / 3 >= 20 and deaths[-1] < LAST * sum(deaths[-4:-1]) / 3:
        add("last_year_deaths", f"{years[-1]}: {deaths[-1]:.0f} deaths against {sum(deaths[-4:-1]) / 3:.0f} a year in the three years before")

    # 5. Mapping of road users and severities
    if m:
        if not ordered_subset(m["users"], USERS):
            add("users", f"road users {m['users']} aren't in the schema's order")
        if not ordered_subset(m["severities"], SEVERITIES):
            add("severities", f"severities {m['severities']} aren't in the schema's order")
        missing = [u for u in m["users"] if u not in meta.get("user_map", {})
                   or str(meta["user_map"][u]).lower().startswith("not separated")]
        if missing:
            add("user_map", f"casualties under {', '.join(missing)}, which user_map doesn't map (or calls not separated)")
        missing = [x for x in m["severities"] if x not in meta.get("severity_map", {})]
        if missing:
            add("severity_map", f"no severity_map entry for {', '.join(missing)}")
        bad = sum(1 for lv in m["levels"] for a in lv["areas"].values() if any(v < 0 for v in a["c"]))
        if bad:
            add("counts", f"{bad} areas with negative counts")
    shares = {k: v for k, v in s.get("death_shares", {}).items() if k != "years"}
    other, window_deaths = shares.get("Other"), s["recent"]["deaths"] * (s["recent"]["years"][1] - s["recent"]["years"][0] + 1)
    info["users_split"] = len(shares) > 1  # False where the source doesn't separate road users at all
    if other is not None and len(shares) > 1 and window_deaths >= 50 and other > OTHER_SHARE:
        add("other_share", f"“Other” road users are {other:.0f}% of deaths, {s['death_shares']['years'][0]} to {s['death_shares']['years'][1]}")
    return found, info


def country_outliers(cities: list[dict]) -> dict[str, dict]:
    """2. Each city's deaths per 100,000 residents (like for like within a country) against its country's median city,
    for countries with three or more cities; a city is flagged when it is COUNTRY_FACTOR times above or below the
    median and its five years' deaths are unlikely at the median rate (p < 0.01)."""
    out, by = {}, {}
    for c in cities:
        by.setdefault(c["country"], []).append(c)
    for country, cs in by.items():
        if len(cs) < 3:
            continue
        med = statistics.median(c["recent"]["deaths_per_100k"] for c in cs)
        for c in cs:
            r = c["recent"]["deaths_per_100k"]
            f = r / med if med else 1
            if f > COUNTRY_FACTOR or f < 1 / COUNTRY_FACTOR:
                n = c["recent"]["deaths"] * (c["recent"]["years"][1] - c["recent"]["years"][0] + 1)
                p = poisson_p(n, n * med / r) if r else 1
                if p < 0.01:
                    out[c["slug"]] = {"check": "rate_vs_country", "msg": f"{r:.2f} deaths per 100,000 residents, {f:.1f} times "
                                      f"the median city in {country} ({med:.2f}); p = {p:.2g} at the median rate"}
    return out


def main() -> None:
    only = sys.argv[1:]
    cities = json.loads((WEB / "cities.json").read_text(encoding="utf-8"))["cities"]
    outliers = country_outliers(cities)
    report, flagged, explained = {}, [], []
    for c in cities:
        if only and c["slug"] not in only:
            continue
        found, info = check_city(c)
        if c["slug"] in outliers:
            found.append(outliers[c["slug"]])
        for f in found:
            why = KNOWN.get((c["slug"], f["check"]))
            if why:
                f["explained"] = why
            (explained if why else flagged).append((c["slug"], f))
        report[c["slug"]] = {"name": c["name"], **info, "findings": found}
    for slug, f in flagged:
        print(f"FLAG  {slug}: {f['check']}: {f['msg']}")
    for slug, f in explained:
        print(f"known {slug}: {f['check']}: {f['msg']} ({f['explained']})")
    n_flag = len({s for s, _ in flagged})
    print(f"audit: {len(report)} cities, {n_flag} flagged ({len(flagged)} findings), {len(explained)} explained")
    if not only:
        write_json(WEB / "audit.json", {
            "schema": 1, "cities_checked": len(report), "cities_flagged": n_flag, "findings": len(flagged), "explained": len(explained),
            "thresholds": {"workday_ratio": list(RATIO), "country_factor": COUNTRY_FACTOR, "year_gap": GAP, "last_year": LAST,
                           "placed": list(PLACED), "other_share": OTHER_SHARE},
            "cities": report}, pretty=True)
    sys.exit(1 if flagged else 0)


if __name__ == "__main__":
    main()
