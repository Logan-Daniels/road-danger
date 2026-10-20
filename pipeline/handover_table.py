"""Print HANDOVER.md section 7, the table of every city, from data/web/*/meta.json, map.json and cities.json.

    .venv/bin/python -m pipeline.handover_table > /tmp/section7.md   (then paste it over section 7)
"""
from __future__ import annotations

import json
import pathlib

R = pathlib.Path(__file__).resolve().parents[1]


def main() -> None:
    import os
    os.chdir(R)
    cities = json.load(open('data/web/cities.json'))['cities']
    JP = {'osaka', 'yokohama', 'nagoya', 'sapporo', 'sendai', 'kawasaki', 'kyoto', 'kobe', 'hiroshima', 'fukuoka'}
    GB = {'birmingham', 'manchester', 'cardiff', 'leeds', 'liverpool', 'sheffield', 'bristol', 'newcastle'}
    def builder(s):
        if s == 'london': return '`cities.london.download`, `.build`, `.links` (`.check_v1` compares with v1)'
        if s == 'toronto': return '`cities.toronto.download`, `.build`'
        if s in GB: return f'`cities.gb {s}`'
        if s in ('glasgow', 'edinburgh'): return f'`cities.scotland {s}`'
        if s in ('austin', 'nyc', 'sf', 'dc'): return f'`cities.usa {s}`'
        if s in ('auckland', 'wellington', 'christchurch'): return f'`cities.nz {s}`'
        if s in ('paris', 'lyon', 'marseille'): return f'`cities.france {s}`'
        if s in JP: return f'`cities.japan {s}`'
        if s == 'buenos-aires': return '`cities.buenos_aires`'
        return f'`cities.{s}`'
    rows = []
    for c in sorted(cities, key=lambda c: (c['country'], c['name'])):
        s = c['slug']; m = json.load(open(f'data/web/{s}/meta.json'))
        mp = R / f'data/web/{s}/map.json'
        if mp.exists():
            j = json.load(open(mp))
            areas = '; '.join(f"{l['label']} ({len(l['areas'])})" for l in j['levels'])
            exp = ', '.join([p['label'] for p in j.get('population', [])] + [t.get('label', t.get('key')) for t in j.get('traffic', [])])
            users = 'all six' if len(j['users']) == 6 else ('one (everyone)' if j['users'] == ['Other'] else ', '.join(j['users']))
            sev = ', '.join(j['severities']) if c['serious'] else ', '.join(x for x in j['severities'] if x != 'serious') + ' (no serious split)'
        else:
            areas, exp, users, sev = 'headline only', '-', '-', '-'
        fd = m['definitions'].get('fatal_days'); fd = f'{fd} d' if fd == 30 else ('24 h' if fd == 1 else 'unstated')
        keys = ('crash', 'collision', 'accident', 'siniestro', 'unfall', 'honhyo', 'stats19', 'infosiga', 'cas)', 'baac', 'ksi', 'traffic accident', 'police', 'vision zero', 'sinistr', 'accidentes')
        ss = m.get('sources') or [{}]
        src = next((x.get('name', '') for x in ss if any(k in x.get('name', '').lower() for k in keys)), ss[0].get('name', ''))
        src = src if len(src) < 95 else src[:92].rsplit(' ', 1)[0] + '...'
        r = c['recent']
        rows.append(f"| {c['name']} (`{s}`) | {builder(s)} | {src} | {m['years'][0]} to {m['years'][1]} | {fd} | {sev} | {users} | {areas} | {exp} | {r['deaths_per_100k']} ({r['years'][0]} to {r['years'][1]}) |")
    lines = ["## 7. Every city (generated from `data/web/*/meta.json`, `map.json` and `cities.json` at the end of run 48)", "",
            f"{len(cities)} cities in {len(set(c['country'] for c in cities))} countries. Commands run as `.venv/bin/python -m pipeline.<command>` from the repo root. The last column is deaths per 100,000 residents a year over the latest five years, as the comparison chart shows it.", "",
            "| City | Builder | Main source | Years | Deaths within | Severities | Road users | Areas | Exposures | Deaths per 100k |", "|---|---|---|---|---|---|---|---|---|---|", *rows, "",
            "Held out of the site: Taipei (section 4.6).", ""]
    def japan_line():
        js = [c for c in cities if c['country'] == 'Japan']
        sh = {c['name']: json.load(open(f"data/web/{c['slug']}/summary.json"))['death_shares'] for c in js}
        top = {n: max((k for k in v if k != 'years'), key=lambda k: v[k]) for n, v in sh.items()}
        ped = [n for n, t in top.items() if t == 'Pedestrian']; other = {n: t for n, t in top.items() if t != 'Pedestrian'}
        car = max(v['Car occupant'] for v in sh.values())
        lo = min(v['Pedestrian'] for v in sh.values()); hi = max(v['Pedestrian'] for v in sh.values())
        yrs = next(iter(sh.values()))['years']
        extra = ('; in ' + ', '.join(f"{n} {t.lower()}s lead" for n, t in other.items())) if other else ''
        return (f"- **Japan, {yrs[0]} to {yrs[1]}:** pedestrians are the largest group of deaths in {len(ped)} of the {len(js)} cities "
                f"({lo:.0f}% to {hi:.0f}% of deaths across all {len(js)}){extra}; car occupants are at most {car:.0f}% anywhere.")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
