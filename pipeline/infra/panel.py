"""Did changes in casualties coincide with 20 mph limits and cycle tracks? London, and Britain's other STATS19 cities.

Builds an area-year panel from each city's map.json (STATS19, severity-adjusted) and the OpenStreetMap measures from
pipeline.infra.ohsome (each year's value is the average of its 1 January snapshot and the next), then looks at it
two ways:
  * areas grouped by which changes they saw between 2010-14 and 2021-25, with the change in people killed or
    seriously injured (KSI) in each group;
  * a Poisson regression of yearly KSI on the share of roads at 20 mph and km of cycle track and of painted lane per
    10 km of road, with area and year fixed effects.
London's errors are clustered by borough; the other cities are pooled, with errors clustered by area.
Traffic calming is left out: OSM's count of London's calming features rose twelvefold from 2020 to 2023, which is a
mapping effort, not building. Both views show associations, not causes.

    .venv/bin/python -m pipeline.infra.panel     (after pipeline.infra.ohsome for every city used)
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from ..common.schema import ROOT

WEB = ROOT / 'data' / 'web'
MEASURES = ['track_km', 'lane_km', 'limit20_km', 'road_km', 'calming_n']
BEFORE, AFTER = range(2010, 2015), range(2021, 2026)
GAIN_20MPH = 0.5  # an area "went 20 mph" if the share of its roads mapped at 20 mph rose by at least 50 points
FIRST_TEN = ['birmingham', 'bristol', 'cardiff', 'edinburgh', 'glasgow', 'leeds', 'liverpool', 'manchester', 'newcastle', 'sheffield']
# every British city but London whose street measures exist (ohsome for the first ten, Overpass's history for the rest)
OTHERS = sorted(c['slug'] for c in json.loads((ROOT / 'data' / 'web' / 'cities.json').read_text())['cities']
                if c.get('ksi_group') == 'stats19' and c['slug'] != 'london'
                and (ROOT / 'data' / 'interim' / c['slug'] / 'infra_wards.parquet').exists())


def r(v, d=3):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), d)


def tidy(d: dict, digits: int = 1) -> dict:
    return {k: (r(v, digits) if isinstance(v, float) else v) for k, v in d.items()}


def casualties(slug: str) -> pd.DataFrame:
    m = json.loads((WEB / slug / 'map.json').read_text())
    years = m['years'] if len(m['years']) > 2 else list(range(m['years'][0], m['years'][1] + 1))
    U, S = len(m['users']), len(m['severities'])
    ped, cyc = m['users'].index('Pedestrian'), m['users'].index('Cyclist')
    rows = []
    for area, a in m['levels'][0]['areas'].items():
        c = np.array(a['c'], dtype=float).reshape(len(years), U, S)
        for i, y in enumerate(years):
            rows.append({'ward': area, 'year': y, 'ksi': c[i, :, :2].sum(), 'all': c[i].sum(),
                         'ped_ksi': c[i, ped, :2].sum(), 'cyc_ksi': c[i, cyc, :2].sum()})
    return pd.DataFrame(rows)


def panel(slug: str) -> pd.DataFrame:
    inf = pd.read_parquet(ROOT / 'data' / 'interim' / slug / 'infra_wards.parquet')
    nxt = inf.assign(year=inf.year - 1)
    mid = inf.merge(nxt, on=['ward', 'year'], suffixes=('', '_next'))
    for k in MEASURES:
        mid[k] = (mid[k] + mid[f'{k}_next']) / 2
    p = casualties(slug).merge(mid[['ward', 'year'] + MEASURES], on=['ward', 'year'], how='left')
    p['share20'] = p.limit20_km / p.road_km
    p['track10'] = p.track_km / p.road_km * 10
    p['lane10'] = p.lane_km / p.road_km * 10
    areas = json.loads((WEB / slug / 'areas.geojson').read_text())['features']
    p['borough'] = p.ward.map({f['properties']['id']: f['properties'].get('p') or slug for f in areas})
    p['city'] = slug
    return p


def groups(p: pd.DataFrame, everyone: str) -> tuple[list[dict], dict]:
    agg = {'ksi': 'sum', 'all': 'sum', 'share20': 'mean', 'track10': 'mean', 'lane10': 'mean'}
    b = p[p.year.isin(BEFORE)].groupby('ward').agg(agg)
    a = p[p.year.isin(AFTER)].groupby('ward').agg(agg)
    gain = a[['share20', 'track10', 'lane10']] - b[['share20', 'track10', 'lane10']]
    cut = {'share20': GAIN_20MPH, 'track10': float(gain.track10.quantile(2 / 3))}
    went20, track = gain.share20 >= cut['share20'], gain.track10 >= cut['track10']
    label = np.select([~went20 & ~track, went20 & ~track, ~went20 & track], ['Neither', '20 mph only', 'Cycle tracks only'], 'Both')
    g = pd.DataFrame({'group': label, 'ksi_before': b.ksi, 'ksi_after': a.ksi, 'all_before': b['all'], 'all_after': a['all']})
    out = []
    for name in ['Neither', '20 mph only', 'Cycle tracks only', 'Both', everyone]:
        d = g if name == everyone else g[g.group == name]
        out.append({'group': name, 'wards': len(d), 'ksi_before': d.ksi_before.sum() / len(BEFORE), 'ksi_after': d.ksi_after.sum() / len(AFTER),
                    'ksi_change_pct': (d.ksi_after.sum() / d.ksi_before.sum() - 1) * 100 if len(d) else None,
                    'all_change_pct': (d.all_after.sum() / d.all_before.sum() - 1) * 100 if len(d) else None})
    return out, {'gain_20mph_points': GAIN_20MPH * 100, 'gain_track_km_per_10km': cut['track10'], 'gain_quantile': 'top third of wards'}


def regression(p: pd.DataFrame, cluster: str, fe: str = 'C(ward) + C(year)') -> dict:
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    d = p.dropna(subset=['share20', 'track10', 'lane10']).copy()
    d = d[d.groupby('ward').ksi.transform('sum') > 0]
    if fe == 'city_years':  # each city's own year effects; each city's first year is the shared base, so the design stays full rank
        d['cy'] = np.where(d.year == d.year.min(), 'base', d.city + '_' + d.year.astype(str))
        fe = 'C(ward) + C(cy, Treatment("base"))'
    res = smf.glm(f'ksi ~ share20 + track10 + lane10 + {fe}', data=d, family=sm.families.Poisson()).fit(
        cov_type='cluster', cov_kwds={'groups': pd.factorize(d[cluster])[0]})
    unit = {'share20': 'all of a ward’s roads at 20 mph, against none', 'track10': 'one more km of cycle track per 10 km of road',
            'lane10': 'one more km of painted cycle lane per 10 km of road'}
    out = {}
    for k, what in unit.items():
        b, se = res.params[k], res.bse[k]
        out[k] = {'what': what, 'pct': (math.exp(b) - 1) * 100, 'lo': (math.exp(b - 1.96 * se) - 1) * 100,
                  'hi': (math.exp(b + 1.96 * se) - 1) * 100, 'p': float(res.pvalues[k])}
    return {'n': int(len(d)), 'wards': int(d.ward.nunique()), 'clusters': int(d[cluster].nunique()),
            'effects': {k: tidy(v, 2) for k, v in out.items()}}


def london() -> None:
    p = panel('london')
    p.to_parquet(ROOT / 'data' / 'interim' / 'london' / 'infra_panel.parquet', index=False)
    t = p.groupby('year')[MEASURES + ['ksi', 'all']].sum()
    t['share20'] = t.limit20_km / t.road_km
    raw = pd.read_parquet(ROOT / 'data' / 'interim' / 'london' / 'infra_wards.parquet').groupby('year')[MEASURES].sum()
    grp, cuts = groups(p, 'All of London')
    out = {
        'years': [int(p.year.min()), int(p.year.max())], 'before': [BEFORE[0], BEFORE[-1]], 'after': [AFTER[0], AFTER[-1]],
        'trend': [{'year': int(y), 'road_km': r(v.road_km, 0), 'share20': r(v.share20), 'track_km': r(v.track_km, 1), 'lane_km': r(v.lane_km, 1),
                   'calming_n': r(v.calming_n, 0), 'ksi': r(v.ksi, 1), 'all': r(v['all'], 0)} for y, v in t.iterrows()],
        'calming_mapping': {str(y): r(raw.calming_n.get(y), 0) for y in (2010, 2020, 2023, 2026)},
        'osm_road_km': {'first': r(raw.road_km.iloc[0], 0), 'first_year': int(raw.index[0]), 'last': r(raw.road_km.iloc[-1], 0), 'last_year': int(raw.index[-1])},
        'groups': [tidy(g) for g in grp],
        'thresholds': tidy(cuts, 3),
        'regression': regression(p, 'borough'),
    }
    (WEB / 'london' / 'infra.json').write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print('London:', json.dumps({k: out[k] for k in ('groups', 'regression')}, ensure_ascii=False)[:1500])


def britain() -> None:
    p = pd.concat([panel(s) for s in OTHERS], ignore_index=True)
    cities = []
    for s, d in p.groupby('city'):
        y0, y1 = d[d.year == d.year.min()], d[d.year == d.year.max()]
        b, a = d[d.year.isin(BEFORE)], d[d.year.isin(AFTER)]
        cities.append({'slug': s, 'name': json.loads((WEB / s / 'meta.json').read_text())['name'], 'areas': int(d.ward.nunique()),
                       'share20_first': y0.limit20_km.sum() / y0.road_km.sum(), 'share20_last': y1.limit20_km.sum() / y1.road_km.sum(),
                       'track_km_first': y0.track_km.sum(), 'track_km_last': y1.track_km.sum(),
                       'ksi_before': b.ksi.sum() / len(BEFORE), 'ksi_after': a.ksi.sum() / len(AFTER),
                       'ksi_change_pct': (a.ksi.sum() / b.ksi.sum() - 1) * 100})
    grp, cuts = groups(p, f'All {len(OTHERS)} cities')
    out = {'cities_used': OTHERS, 'years': [int(p.year.min()), int(p.year.max())], 'before': [BEFORE[0], BEFORE[-1]], 'after': [AFTER[0], AFTER[-1]],
           'cities': [tidy(c, 3) for c in sorted(cities, key=lambda c: -c['share20_last'])], 'groups': [tidy(g) for g in grp],
           'thresholds': tidy(cuts, 3), 'regression': regression(p, 'ward'),
           # each city with its own year effects, so city-wide trends (recording, policing, the pandemic) can't drive the result
           'regression_city_years': regression(p, 'ward', 'city_years')}
    (WEB / 'infra_gb.json').write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(pd.DataFrame(cities).round(3).to_string())
    print('Other cities:', json.dumps({k: out[k] for k in ('regression', 'regression_city_years')}, ensure_ascii=False)[:2500])


if __name__ == '__main__':
    import sys
    if 'britain' not in sys.argv[1:]:
        london()
    britain()
