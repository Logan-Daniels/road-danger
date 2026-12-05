"""How sensitive are the page's findings? Each finding is recomputed under other reasonable choices: the denominator
(residents or workday population), the years (2016 to 2020 against 2021 to 2025, or three years either side of the
lockdowns), how long after a crash a death counts (deaths within 24 hours or at the scene scaled by the conventional
factor of 1.3), traffic instead of people (British and US cities' counted main roads), and, for London's main roads,
the adjustment for chance (empirical Bayes against raw rates). Writes data/web/robustness.json, which the page quotes.

    .venv/bin/python -m pipeline.robustness
"""
from __future__ import annotations

import json
import statistics

import pandas as pd

from .common.export import write_json
from .common.schema import WEB

FACTOR = 1.3  # ECMT's conventional factor from deaths at the scene or within 24 hours to deaths within 30 days
BIG = 20      # deaths a year for a "big" city, as on the page
# Japan's own ratio of deaths within 30 days to deaths within 24 hours in 2010, from the Cabinet Office's Ninth Fundamental
# Traffic Safety Program (part 1, chapter 1, section 2), for comparison with the conventional factor
JAPAN_2010 = {"ratio": 1.18, "source": "Cabinet Office of Japan, Ninth Fundamental Traffic Safety Program",
              "url": "https://www8.cao.go.jp/koutu/kihon/keikaku9/english/pdf/part1chapter1_section2.pdf"}
FACTOR_SOURCE = {"source": "European Conference of Ministers of Transport (ECMT), as cited by the US Bureau of Transportation Statistics",
                 "url": "https://www.bts.gov/archive/publications/africa_road_safety_review/appendixA"}
INNER = {"Camden", "City of London", "Hackney", "Hammersmith and Fulham", "Haringey", "Islington", "Kensington and Chelsea",
         "Lambeth", "Lewisham", "Newham", "Southwark", "Tower Hamlets", "Wandsworth", "Westminster"}  # ONS's Inner London


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def the(country: str) -> str:
    return f"the {country}" if country in ("United States", "United Kingdom", "Netherlands") else country


def load(slug: str, name: str):
    p = WEB / slug / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def spearman(a: list[float], b: list[float]) -> float:
    return round(float(pd.Series(a).rank().corr(pd.Series(b).rank())), 2)


def short(c: dict) -> bool:
    return c.get("fatal_days") == 1 or c.get("fatal_rule") == "scene"


def window(c: dict, s: dict, y0: int, y1: int, denom: str = "r", scale: bool = False) -> float | None:
    """Deaths a year per 100,000 over y0 to y1 (every year present), per resident or per workday population."""
    ys = [y for y in range(y0, y1 + 1)]
    if any(y not in s["years"] for y in ys):
        return None
    d = sum(s["deaths"][s["years"].index(y)] for y in ys) / len(ys) * (FACTOR if scale and short(c) else 1)
    pop = c["population"] * (c["workday"]["ratio"] if denom == "w" else 1)
    return d / pop * 1e5


def fold(rates: dict) -> tuple[float, str, str]:
    lo, hi = min(rates, key=rates.get), max(rates, key=rates.get)
    return round(rates[hi] / rates[lo], 1), lo, hi


def country_medians(cities: list[dict], value) -> list[tuple[str, float]]:
    by = {}
    for c in cities:
        v = value(c)
        if v is not None:
            by.setdefault(c["country"], []).append(v)
    return sorted(((k, statistics.median(v)) for k, v in by.items() if len(v) >= 3), key=lambda kv: -kv[1])


def eb(count: list[float], exp: list[float]) -> list[float]:
    """Empirical Bayes rates (gamma-Poisson, method of moments), as in exposure.eb_rates and the page's map."""
    ok = [e > 0 for e in exp]
    Y = sum(c for c, o in zip(count, ok) if o)
    E = sum(e for e, o in zip(exp, ok) if o)
    n = sum(ok)
    m = Y / E
    s2 = sum(e * (c / e - m) ** 2 for c, e, o in zip(count, exp, ok) if o)
    v = max(s2 / E - m / (E / n), 1e-12)
    a, b = m * m / v, m / v
    return [(c + a) / (e + b) if o else float("nan") for c, e, o in zip(count, exp, ok)]


def traffic_rates(cities: list[dict], country: str, sevs: tuple[str, ...]) -> dict[str, float]:
    """Casualties of the given severities on each city's counted main roads per 100 million vehicle-km on them, over
    its latest five years, counting only the years in which an area's roads were counted."""
    out = {}
    for c in cities:
        if c["country"] != country or not c["map"]:
            continue
        m = load(c["slug"], "map.json")
        if not any(t["key"] == "t" for t in m["traffic"]):
            continue
        Y, NU, NS = m["years"], len(m["users"]), len(m["severities"])
        idx = [m["severities"].index(k) for k in sevs if k in m["severities"]]
        ys = [i for i, y in enumerate(Y) if c["recent"]["years"][0] <= y <= c["recent"]["years"][1]]
        n = e = 0.0
        for a in m["levels"][0]["areas"].values():
            t, arr = a.get("t"), a.get("m") or a["c"]
            for y in ys if t else []:
                if t[y] > 0:
                    e += t[y]
                    n += sum(arr[(y * NU + u) * NS + k] for u in range(NU) for k in idx)
        if e > 0:
            out[c["slug"]] = n / e * 100
    return out


def london_roads() -> dict:
    """London's main-road stretches: killed or seriously injured per 100 million vehicle-km, raw and adjusted for chance,
    for the page's years and for the four years before."""
    m, links, ls = load("london", "map.json"), load("london", "links.geojson"), load("london", "links_summary.json")
    Y = m["years"]

    def period(y0: int, y1: int) -> pd.DataFrame:
        rows = []
        for f in links["features"]:
            p = f["properties"]
            c = e = n = 0.0
            for y in range(Y.index(y0), Y.index(y1) + 1):
                if p["t"][y] > 0:
                    e += p["t"][y]
                    c += p["f"][y] + p["s"][y]
                    n += 1
            rows.append({"id": p["id"], "road": p.get("n"), "borough": str(p.get("p") or "").replace("&", "and"), "ksi": c, "exp": e,
                         "per_year": e / n if n else 0.0})
        d = pd.DataFrame(rows)
        d["eb"] = [x * 100 for x in eb(d["ksi"].tolist(), d["exp"].tolist())]
        d["raw"] = [k / e * 100 if e > 0 else float("nan") for k, e in zip(d["ksi"], d["exp"])]
        return d[d["exp"] > 0]

    y0, y1 = ls["years"]
    base, before = period(y0, y1), period(y0 - 4, y0 - 1)
    ranked = base[base["per_year"] >= 1]  # the page ranks stretches carrying a million vehicle-km a year or more
    top_eb, top_raw_all = ranked.nlargest(20, "eb"), base.nlargest(20, "raw")
    top_raw = ranked.nlargest(20, "raw")
    prev = before[before["per_year"] >= 1].nlargest(20, "eb")
    inner = lambda d: round(float(d["borough"].isin(INNER).mean()) * 100)
    return {
        "years": [y0, y1], "before": [y0 - 4, y0 - 1], "stretches": int(len(base)), "spearman_raw_eb": spearman(base["raw"].tolist(), base["eb"].tolist()),
        "raw_top20_quiet": int((top_raw_all["per_year"] < 1).sum()), "top20_overlap_raw_eb": int(len(set(top_eb["id"]) & set(top_raw["id"]))),
        "inner_share_eb": inner(top_eb), "inner_share_raw": inner(top_raw), "inner_share_before": inner(prev),
        "top20_overlap_before": int(len(set(top_eb["id"]) & set(prev["id"]))),
    }


def main() -> None:
    cities = json.loads((WEB / "cities.json").read_text(encoding="utf-8"))["cities"]
    by = {c["slug"]: c for c in cities}
    names = {c["slug"]: c["name"] for c in cities}
    S = {c["slug"]: load(c["slug"], "summary.json") for c in cities}
    out: dict = {"factor": FACTOR, "factor_source": FACTOR_SOURCE, "japan_2010": JAPAN_2010}
    people = [c for c in cities if c.get("totals_unit") != "collisions"]

    # The denominator: residents against workday population, for the cities with both (rank 1 is the highest rate)
    wc = [c for c in cities if c.get("denom") == "w"]
    r = pd.Series({c["slug"]: c["recent"]["deaths_per_100k"] for c in wc})
    w = pd.Series({c["slug"]: c["recent"]["deaths_per_100k_w"] for c in wc})
    mv = w.rank(ascending=False) - r.rank(ascending=False)  # places further down the ranking (safer) on workday population
    thr = max(10, round(len(wc) / 10))  # a tenth of the ranking, and at least ten places
    out["denominator"] = {"cities": len(wc), "spearman": spearman(r.tolist(), w.tolist()), "moved": int((mv.abs() >= thr).sum()), "moved_threshold": thr,
                          "safer": [[names[s], int(v)] for s, v in mv.sort_values(ascending=False).head(3).items() if v > 0],
                          "worse": [[names[s], int(-v)] for s, v in mv.sort_values().head(3).items() if v < 0]}

    # The years: 2016 to 2020 against 2021 to 2025, each city on its own denominator
    A, B = {}, {}
    for c in people:
        a, b = window(c, S[c["slug"]], 2016, 2020, c["denom"]), window(c, S[c["slug"]], 2021, 2025, c["denom"])
        if a is not None and b is not None:
            A[c["slug"]], B[c["slug"]] = a, b
    top = lambda d, k=10: set(sorted(d, key=d.get, reverse=True)[:k])
    out["windows"] = {"cities": len(A), "spearman": spearman(list(A.values()), [B[s] for s in A]), "top10_same": len(top(A) & top(B))}

    # How long after a crash a death counts: deaths within 24 hours or at the scene scaled by 1.3
    base = pd.Series({c["slug"]: c["recent"]["deaths_per_100k"] for c in cities})
    scaled = pd.Series({c["slug"]: c["recent"]["deaths_per_100k"] * (FACTOR if short(c) else 1) for c in cities})
    sh = [c["slug"] for c in cities if short(c)]
    up = (base.rank(ascending=False) - scaled.rank(ascending=False))[sh]
    out["definitions"] = {"cities": len(sh), "in_japan": sum(1 for s in sh if by[s]["country"] == "Japan"), "median_up": int(round(up.median())),
                          "spearman": spearman(base.tolist(), scaled.tolist()), "lowest_before": names[base.idxmin()], "lowest_after": names[scaled.idxmin()]}

    # Traffic instead of people: British cities' killed or seriously injured, and US cities' deaths, on counted main roads
    gb = traffic_rates(cities, "United Kingdom", ("fatal", "serious"))
    us = traffic_rates(cities, "United States", ("fatal",))
    gbs, uss = sorted(gb), sorted(us)
    gbt = pd.Series(gb)
    out["traffic_gb"] = {"cities": len(gb), "years": by["london"]["recent"]["years"],
                         "spearman_resident": spearman([by[s]["recent"]["ksi_per_100k"] for s in gbs], [gb[s] for s in gbs]),
                         "spearman_workday": spearman([by[s]["recent"]["ksi_per_100k_w"] for s in gbs], [gb[s] for s in gbs]),
                         "lowest": names[gbt.idxmin()], "highest": names[gbt.idxmax()], "london_rank": int(gbt.rank(ascending=False)["london"])}
    out["traffic_us"] = {"cities": len(us), "spearman_resident": spearman([by[s]["recent"]["deaths_per_100k"] for s in uss], [us[s] for s in uss]),
                         "spearman_workday": spearman([by[s]["recent"]["deaths_per_100k_w"] for s in uss], [us[s] for s in uss]),
                         "lowest": names[min(us, key=us.get)], "highest": names[max(us, key=us.get)]}
    out["london_roads"] = lr = london_roads()

    findings = []
    def finding(key: str, text: str, tests: list[tuple]) -> None:
        """tests: (what was changed, the result, whether the finding holds, and optionally a sentence saying how it bends)"""
        findings.append({"key": key, "finding": text, "holds": sum(1 for t in tests if t[2]), "of": len(tests),
                         "tests": [{"test": t[0], "result": t[1], "holds": bool(t[2]), **({"say": t[3]} if len(t) > 3 else {})} for t in tests]})

    # Big cities' rates vary many times over
    big = [c for c in people if c["recent"]["deaths"] >= BIG and not short(c)]
    def span(rates: dict) -> tuple[str, str, bool]:
        f, lo, hi = fold(rates)
        return f"{f:g}-fold, {names[lo]} to {names[hi]}", "", f >= 5
    tests = []
    for label, rates in (("Per resident, 2021 to 2025 (as on the page)", {c["slug"]: c["recent"]["deaths_per_100k"] for c in big}),
                         ("Per workday population", {c["slug"]: c["recent"]["deaths_per_100k_w"] for c in big if c["denom"] == "w"}),
                         ("Per resident, 2016 to 2020", {c["slug"]: v for c in big if (v := window(c, S[c["slug"]], 2016, 2020)) is not None}),
                         ("With deaths within 24 hours or at the scene scaled by 1.3",
                          {c["slug"]: c["recent"]["deaths_per_100k"] * (FACTOR if short(c) else 1) for c in people if c["recent"]["deaths"] * (FACTOR if short(c) else 1) >= BIG})):
        res, _, ok = span(rates)
        tests.append((label, res, ok))
    finding("range", "Big cities’ death rates differ many times over", tests)

    # One country's cities have the highest rates
    def lead(meds: list) -> tuple[str, str]:
        (k1, m1), (k2, m2) = meds[0], meds[1]
        return k1, f"{k1}: median {m1:.2f}, {m1 / m2:.1f} times {k2}"
    first = country_medians(cities, lambda c: c["recent"]["deaths_per_100k"])[0][0]
    tests = []
    for label, meds in (("Per resident, 2021 to 2025 (as on the page)", country_medians(cities, lambda c: c["recent"]["deaths_per_100k"])),
                        ("Per workday population, among countries with it", country_medians(wc, lambda c: c["recent"]["deaths_per_100k_w"])),
                        ("Per resident, 2016 to 2020", country_medians(cities, lambda c: window(c, S[c["slug"]], 2016, 2020))),
                        ("With deaths within 24 hours or at the scene scaled by 1.3", country_medians(cities, lambda c: c["recent"]["deaths_per_100k"] * (FACTOR if short(c) else 1)))):
        k, res = lead(meds)
        tests.append((label, res, k == first, f"{label}, cities in {the(k)} have the highest rates."))
    finding("country", f"Cities in {the(first)} have the highest rates", tests)

    # Deaths have barely moved in the typical city: five years against five, and three against three either side of
    # the lockdown years
    def changes(y0a: int, y1a: int, y0b: int, y1b: int) -> list[float]:
        out_ = []
        for c in people:
            s = S[c["slug"]]
            a, b = window(c, s, y0a, y1a), window(c, s, y0b, y1b)
            if a and b is not None:  # every city with both periods, as on the page
                out_.append((b / a - 1) * 100)
        return out_
    tests = []
    for label, ch in (("Latest five years against the five before (as on the page)",
                       [c["trend"]["change_pct"] for c in cities if c.get("trend") and c["trend"]["after"][1] - c["trend"]["after"][0] == 4 and c["trend"]["change_pct"] is not None]),
                      ("2023 to 2025 against 2017 to 2019, leaving out the lockdown years", changes(2017, 2019, 2023, 2025))):
        m, f = statistics.median(ch), sum(1 for x in ch if x < 0) / len(ch)
        tests.append((label, f"median {m:+.1f}%".replace("-", "−") + f", fewer deaths in {sum(1 for x in ch if x < 0)} of {len(ch)}", abs(m) <= 5 and 0.35 <= f <= 0.65,
                      f"Comparing {label[0].lower() + label[1:]}, the median city’s road deaths {'rose' if m > 0 else 'fell'} {abs(m):.1f}% and {sum(1 for x in ch if x < 0)} of {len(ch)} cities had fewer."))
    finding("trend", "In the typical city, road deaths have barely moved", tests)

    # Pedestrians are the largest group killed in about half the cities that record road users
    def ped(shares: list[dict]) -> tuple[int, int]:
        return sum(1 for s in shares if all(v <= s["Pedestrian"] for k, v in s.items() if k != "Pedestrian")), len(shares)
    now = [{k: v for k, v in c["shares"].items() if k != "years"} for c in cities if c.get("shares") and "Pedestrian" in c["shares"]]
    before = []
    for c in cities:
        s = S[c["slug"]]
        if not (c.get("shares") and s.get("deaths_by_user") and all(y in s["years"] for y in range(2016, 2021))):
            continue
        sh_ = {u: sum(v[s["years"].index(y)] for y in range(2016, 2021)) for u, v in s["deaths_by_user"].items()}
        if sum(sh_.values()) > 0 and "Pedestrian" in sh_ and len(sh_) > 1:
            before.append(sh_)
    (a1, n1), (a2, n2) = ped(now), ped(before)
    finding("pedestrians", "Pedestrians are the largest group killed in about half the cities that record road users",
            [("Latest five years (as on the page)", f"{a1} of {n1} cities", 0.35 <= a1 / n1 <= 0.65),
             ("2016 to 2020", f"{a2} of {n2} cities", 0.35 <= a2 / n2 <= 0.65)])

    # London's most dangerous main roads are central
    finding("london_roads", "London’s most dangerous main roads per vehicle-km are central", [
        (f"Adjusted for chance, {lr['years'][0]} to {lr['years'][1]} (as on the page)", f"{lr['inner_share_eb']}% of the top 20 stretches in Inner London", lr["inner_share_eb"] > 50),
        ("Raw rates, stretches carrying a million vehicle-km a year or more", f"{lr['inner_share_raw']}% in Inner London", lr["inner_share_raw"] > 50),
        (f"Adjusted for chance, {lr['before'][0]} to {lr['before'][1]}", f"{lr['inner_share_before']}% in Inner London", lr["inner_share_before"] > 50)])

    # British cities' serious injuries: the same cities lowest and highest per person and per vehicle-km
    gbc = [c for c in cities if c.get("ksi_group") == "stats19" and c["recent"].get("ksi_per_100k_w") is not None]
    kw = pd.Series({c["slug"]: c["recent"]["ksi_per_100k_w"] for c in gbc})
    lo, hi = kw.idxmin(), kw.idxmax()
    def ends(series: pd.Series) -> tuple[str, bool]:
        rk = series.rank()
        place = lambda n, end: f"the {end}" if n == 1 else f"{ordinal(n)} {end}"
        return (f"{names[lo]} {place(int(rk[lo]), 'lowest')}, {names[hi]} {place(int(len(series) + 1 - rk[hi]), 'highest')} of {len(series)}",
                rk[lo] <= 3 and rk[hi] >= len(series) - 2)
    tests = [("Per workday population (as on the page)", *ends(kw)),
             ("Per resident", *ends(pd.Series({c["slug"]: c["recent"]["ksi_per_100k"] for c in gbc}))),
             ("Per 100 million vehicle-km on counted main roads", *ends(gbt[[s for s in kw.index if s in gbt.index]]),
              f"Per vehicle-km on counted main roads, {names[gbt.idxmax()]} has the most and {names[gbt.idxmin()]} the fewest, with {names[lo]} {ordinal(int(gbt.rank()[lo]))} lowest and {names[hi]} {ordinal(int(len(gbt) + 1 - gbt.rank()[hi]))} highest.")]
    finding("british", f"Among British cities, {names[lo]} has the fewest people killed or seriously injured and {names[hi]} the most", tests)

    # Toronto's roads are deadlier than London's
    t, l = by["toronto"], by["london"]
    tb, lb = window(t, S["toronto"], 2016, 2020), window(l, S["london"], 2016, 2020)
    finding("toronto", "Toronto’s roads are deadlier than London’s", [
        ("Per workday population (as on the page)", f"{t['recent']['deaths_per_100k_w']:.2f} against {l['recent']['deaths_per_100k_w']:.2f}", t["recent"]["deaths_per_100k_w"] > l["recent"]["deaths_per_100k_w"]),
        ("Per resident", f"{t['recent']['deaths_per_100k']:.2f} against {l['recent']['deaths_per_100k']:.2f}", t["recent"]["deaths_per_100k"] > l["recent"]["deaths_per_100k"]),
        ("Per resident, 2016 to 2020", f"{tb:.2f} against {lb:.2f}", tb > lb)])

    out["findings"] = findings
    write_json(WEB / "robustness.json", out, pretty=True)
    for f in findings:
        print(f"{f['holds']}/{f['of']}  {f['finding']}")
        for t_ in f["tests"]:
            print(f"      {'holds' if t_['holds'] else 'BENDS'}  {t_['test']}: {t_['result']}")
    print({k: v for k, v in out.items() if k != "findings"})


if __name__ == "__main__":
    main()
