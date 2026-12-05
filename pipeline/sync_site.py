"""Copy the web files into the site repo: data/web/ to logan-daniels.com/public/data/road-danger/ (served to the map),
and the small summaries that the page's text quotes to src/data/road-danger/ (imported at build time, so every number
in the text comes from a computed output).

    .venv/bin/python -m pipeline.sync_site
"""
from __future__ import annotations

import shutil

from .common.schema import ROOT, WEB
from . import robustness, site_facts

SITE = ROOT.parent / "logan-daniels.com"
QUOTED = ("summary.json", "meta.json", "links_summary.json", "infra.json")


def main() -> None:
    site_facts.main()  # data/web/build.json and cities.csv, from the outputs and the code
    robustness.main()  # data/web/robustness.json: each finding under other reasonable choices
    public, src = SITE / "public" / "data" / "road-danger", SITE / "src" / "data" / "road-danger"
    for d in (public, src):
        if d.exists():
            shutil.rmtree(d)
    shutil.copytree(WEB, public)
    src.mkdir(parents=True)
    shutil.copy2(WEB / "cities.json", src / "cities.json")
    if (WEB / "london" / "cid_check.json").exists():
        shutil.copy2(WEB / "london" / "cid_check.json", src / "london_cid.json")
    shutil.copy2(ROOT / "data" / "left_out.json", src / "left_out.json")  # places checked and left out (curated)
    for name in ("build.json", "audit.json", "robustness.json"):  # the page's "How I built it" figures and the data audit
        if (WEB / name).exists():
            shutil.copy2(WEB / name, src / name)
    if (WEB / "infra_gb.json").exists():
        shutil.copy2(WEB / "infra_gb.json", src / "infra_gb.json")
    for city in sorted(p for p in WEB.iterdir() if p.is_dir()):
        for name in QUOTED:
            if (city / name).exists():
                shutil.copy2(city / name, src / f"{city.name}_{name}")
    files = [f for f in public.rglob("*") if f.is_file()]
    print(f"public/data/road-danger: {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB; "
          f"largest {max(f.stat().st_size for f in files) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
