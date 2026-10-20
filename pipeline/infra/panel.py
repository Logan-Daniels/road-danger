"""London, 2010 to 2025: did changes in casualties coincide with 20 mph limits, cycle tracks and traffic calming?

Builds a ward-year panel from the casualties in London's map.json (STATS19, severity-adjusted) and the OpenStreetMap
measures from pipeline.infra.ohsome (each year's value is the average of its 1 January snapshot and the next), then
looks at it two ways:
  * wards grouped by which changes they saw between 2010-14 and 2021-25, with the change in people killed or seriously
    injured in each group;
  * a Poisson regression of yearly KSI on the share of roads at 20 mph and km of cycle track and of painted lane per 10 km
    of road, with ward and year fixed effects and errors clustered by borough.
Traffic calming is left out of both: OSM's count of London's calming features rose twelvefold from 2020 to 2023, which is
a mapping effort, not building.
Both show associations, not causes, and OSM's history measures mapping as well as building.

    .venv/bin/python -m pipeline.infra.panel     (after pipeline.infra.ohsome)
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from ..common.schema import ROOT

WEB = ROOT / 'data' / 'web' / 'london'
INTERIM = ROOT / 'data' / 'interim' / 'london'
MEASURES = ['track_km', 'lane_km', 'limit20_km', 'road_km', 'calming_n']
BEFORE, AFTER = range(2010, 2015), range(2021, 2026)
GAIN_20MPH = 0.5  # a ward "went 20 mph" if the share of its roads mapped at 20 mph rose by at least 50 points


def r(v, d=3):
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), d)


def casualties() -> pd.DataFrame:
    m = json.loads((WEB / 'map.json').read_text())
    years = m['years'] if len(m['years']) > 2 else list(range(m['years'][0], m['years'][1] + 1))
    U, S = len(m['users']), len(m['severities'])
    ped, cyc = m['users'].index('Pedestrian'), m['users'].index('Cyclist')
    rows = []
    for ward, a in m['levels'][0]['areas'].items():
        c = np.array(a['c'], dtype=float).reshape(len(years), U, S)
        for i, y in enumerate(years):
            rows.append({'ward': ward, 'year': y, 'ksi': c[i, :, :2].sum(), 'all': c[i].sum(),
                         'ped_ksi': c[i, ped, :2].sum(), 'cyc_ksi': c[i, cyc, :2].sum()})
    return pd.DataFrame(rows)


def panel() -> pd.DataFrame:
    inf = pd.read_parquet(INTERIM / 'infra_wards.parquet')
    nxt = inf.assign(year=inf.year - 1)
    mid = inf.merge(nxt, on=['ward', 'year'], suffixes=('', '_next'))
    for k in MEASURES:
        mid[k] = (mid[k] + mid[f'{k}_next']) / 2
    p = casualties().merge(mid[['ward', 'year'] + MEASURES], on=['ward', 'year'], how='left')
    p['share20'] = p.limit20_km / p.road_km
    p['track10'] = p.track_km / p.road_km * 10
    p['lane10'] = p.lane_km / p.road_km * 10
    p['calm_km'] = p.calming_n / p.road_km
    areas = json.loads((WEB / 'areas.geojson').read_text())['features']
    p['borough'] = p.ward.map({f['properties']['id']: f['properties'].get('p') for f in areas})
    return p


def groups(p: pd.DataFrame) -> tuple[list[dict], dict]:
    agg = {'ksi': 'sum', 'all': 'sum', 'share20': 'mean', 'track10': 'mean', 'lane10': 'mean', 'calm_km': 'mean'}
    b = p[p.year.isin(BEFORE)].groupby('ward').agg(agg)
    a = p[p.year.isin(AFTER)].groupby('ward').agg(agg)
    gain = a[['share20', 'track10', 'lane10', 'calm_km']] - b[['share20', 'track10', 'lane10', 'calm_km']]
    cut = {'share20': GAIN_20MPH, 'track10': float(gain.track10.quantile(2 / 3))}
    went20, track = gain.share20 >= cut['share20'], gain.track10 >= cut['track10']
    label = np.select([~went20 & ~track, went20 & ~track, ~went20 & track], ['Neither', '20 mph only', 'Cycle tracks only'], 'Both')
    g = pd.DataFrame({'group': label, 'ksi_before': b.ksi, 'ksi_after': a.ksi, 'all_before': b['all'], 'all_after': a['all']})
    out = []
    for name in ['Neither', '20 mph only', 'Cycle tracks only', 'Both', 'All of London']:
        d = g if name == 'All of London' else g[g.group == name]
        out.append({'group': name, 'wards': len(d), 'ksi_before': d.ksi_before.sum() / len(BEFORE), 'ksi_after': d.ksi_after.sum() / len(AFTER),
                    'ksi_change_pct': (d.ksi_after.sum() / d.ksi_before.sum() - 1) * 100,
                    'all_change_pct': (d.all_after.sum() / d.all_before.sum() - 1) * 100})
    return out, {'gain_20mph_points': GAIN_20MPH * 100, 'gain_track_km_per_10km': cut['track10'], 'gain_quantile': 'top third of wards'}


def regression(p: pd.DataFrame) -> dict:
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    d = p.dropna(subset=['share20', 'track10', 'lane10', 'calm_km', 'borough']).copy()
    d = d[d.groupby('ward').ksi.transform('sum') > 0]
    res = smf.glm('ksi ~ share20 + track10 + lane10 + C(ward) + C(year)', data=d, family=sm.families.Poisson()).fit(
        cov_type='cluster', cov_kwds={'groups': pd.factorize(d.borough)[0]})
    unit = {'share20': (1, 'all of a ward’s roads at 20 mph, against none'), 'track10': (1, 'one more km of cycle track per 10 km of road'),
            'lane10': (1, 'one more km of painted cycle lane per 10 km of road')}
    out = {}
    for k, (du, what) in unit.items():
        b, se = res.params[k], res.bse[k]
        out[k] = {'what': what, 'pct': (math.exp(b * du) - 1) * 100, 'lo': (math.exp((b - 1.96 * se) * du) - 1) * 100,
                  'hi': (math.exp((b + 1.96 * se) * du) - 1) * 100, 'p': float(res.pvalues[k])}
    return {'n': int(len(d)), 'wards': int(d.ward.nunique()), 'clusters': int(d.borough.nunique()), 'effects': out}


def main() -> None:
    p = panel()
    p.to_parquet(INTERIM / 'infra_panel.parquet', index=False)
    t = p.groupby('year')[MEASURES + ['ksi', 'all']].sum()
    t['share20'] = t.limit20_km / t.road_km
    raw = pd.read_parquet(INTERIM / 'infra_wards.parquet').groupby('year')[MEASURES].sum()
    grp, cuts = groups(p)
    reg = regression(p)
    out = {
        'years': [int(p.year.min()), int(p.year.max())], 'before': [BEFORE[0], BEFORE[-1]], 'after': [AFTER[0], AFTER[-1]],
        'trend': [{'year': int(y), 'road_km': r(v.road_km, 0), 'share20': r(v.share20), 'track_km': r(v.track_km, 1), 'lane_km': r(v.lane_km, 1),
                   'calming_n': r(v.calming_n, 0), 'ksi': r(v.ksi, 1), 'all': r(v['all'], 0)} for y, v in t.iterrows()],
        'calming_mapping': {str(y): r(raw.calming_n.get(y), 0) for y in (2010, 2020, 2023, 2026)},
        'osm_road_km': {'first': r(raw.road_km.iloc[0], 0), 'first_year': int(raw.index[0]), 'last': r(raw.road_km.iloc[-1], 0), 'last_year': int(raw.index[-1])},
        'groups': [{k: (r(v, 1) if isinstance(v, float) else v) for k, v in g.items()} for g in grp],
        'thresholds': {k: (r(v, 3) if isinstance(v, float) else v) for k, v in cuts.items()},
        'regression': {**{k: v for k, v in reg.items() if k != 'effects'},
                       'effects': {k: {kk: (r(vv, 2) if isinstance(vv, float) else vv) for kk, vv in v.items()} for k, v in reg['effects'].items()}},
    }
    (WEB / 'infra.json').write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(t[['road_km', 'share20', 'track_km', 'lane_km', 'calming_n', 'ksi']].round(2).to_string())
    print(json.dumps({k: out[k] for k in ('osm_road_km', 'calming_mapping', 'groups', 'thresholds', 'regression')}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
