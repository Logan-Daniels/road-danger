"""Yearly OpenStreetMap measures of street design for London's 2011 wards, from the ohsome API, which reads OSM's
full edit history. Each measure is a snapshot on 1 January of every year from 2010 to 2026:

  track_km     protected cycle tracks and cycleways (highway=cycleway, or cycleway[:side]=track on a road)
  lane_km      painted cycle lanes (cycleway[:side]=lane)
  limit20_km   public roads mapped with maxspeed=20 mph
  road_km      all public roads (trunk to living streets), the denominator for shares
  calming_n    traffic-calming features (traffic_calming=* on a node: humps, cushions, tables, chicanes)

OSM's history measures mapping as well as building: a road can be mapped at 20 mph years after its limit changed.
Works for any city with small areas in data/web/<slug>/areas.geojson. Results are cached in data/raw/<slug>/ohsome/
and written to data/interim/<slug>/infra_wards.parquet (one row per area and year, whatever the city's areas are called).

    .venv/bin/python -m pipeline.infra.ohsome [slug ...]      (default: london)
"""
from __future__ import annotations

import json
import sys
import time

import pandas as pd
import requests

from ..common.schema import ROOT

API = 'https://api.ohsome.org/v1/elements/{agg}/groupBy/boundary'
TIME = '2010-01-01/2026-01-01/P1Y'
ROADS = 'trunk,primary,secondary,tertiary,unclassified,residential,living_street'
MEASURES = {
    'track_km': ('length', 'type:way and (highway=cycleway or cycleway=track or cycleway:both=track or cycleway:left=track or cycleway:right=track)'),
    'lane_km': ('length', 'type:way and (cycleway=lane or cycleway:both=lane or cycleway:left=lane or cycleway:right=lane)'),
    'limit20_km': ('length', f'type:way and highway in ({ROADS}) and maxspeed="20 mph"'),
    'road_km': ('length', f'type:way and highway in ({ROADS})'),
    'calming_n': ('count', 'type:node and traffic_calming=*'),
}
cache_dir = lambda slug: ROOT / 'data' / 'raw' / slug / 'ohsome'
out_file = lambda slug: ROOT / 'data' / 'interim' / slug / 'infra_wards.parquet'


def wards(slug: str = 'london') -> dict:
    fc = json.loads((ROOT / 'data' / 'web' / slug / 'areas.geojson').read_text())
    from shapely.geometry import mapping, shape
    from shapely.validation import make_valid
    for f in fc['features']:
        f['id'] = f['properties']['id']
        f['properties'] = {'id': f['properties']['id'], 'p': f['properties'].get('p')}
        g = shape(f['geometry'])
        if not g.is_valid:  # ohsome answers HTTP 500 for self-intersecting rings
            g = make_valid(g)
            if g.geom_type == 'GeometryCollection':
                from shapely.ops import unary_union
                g = unary_union([x for x in g.geoms if x.geom_type in ('Polygon', 'MultiPolygon')])
            f['geometry'] = mapping(g)
    return fc


def query(agg: str, flt: str, fc: dict, tries: int = 4) -> list:
    for attempt in range(1, tries + 1):
        try:
            r = requests.post(API.format(agg=agg), data={'bpolys': json.dumps(fc), 'time': TIME, 'filter': flt, 'timeout': 600},
                              headers={'User-Agent': 'road-danger (logan-daniels.com)'}, timeout=900)
            if r.status_code == 200:
                return r.json()['groupByResult']
            print(f'  HTTP {r.status_code}: {r.text[:200]}', flush=True)
        except requests.RequestException as e:
            print(f'  attempt {attempt}: {e}', flush=True)
        time.sleep(20 * attempt)
    raise RuntimeError('ohsome request failed')


def fetch(name: str, agg: str, flt: str, fc: dict, slug: str = 'london') -> list:
    cache = cache_dir(slug) / f'{name}.json'
    if cache.exists():
        return json.loads(cache.read_text())
    t0 = time.time()
    try:
        res = query(agg, flt, fc, tries=1)
    except RuntimeError:  # too big in one go: one request per borough
        res = []
        for b in sorted({str(f['properties']['p']) for f in fc['features']}):
            part = {'type': 'FeatureCollection', 'features': [f for f in fc['features'] if str(f['properties']['p']) == b]}
            res += query(agg, flt, part)
    cache.write_text(json.dumps(res))
    print(f'{slug} {name}: {len(res)} areas in {time.time() - t0:.0f} s', flush=True)
    return res


def run(slug: str) -> None:
    cache_dir(slug).mkdir(parents=True, exist_ok=True)
    out_file(slug).parent.mkdir(parents=True, exist_ok=True)
    fc = wards(slug)
    rows = []
    for name, (agg, flt) in MEASURES.items():
        for g in fetch(name, agg, flt, fc, slug):
            for r in g['result']:
                rows.append({'ward': g['groupByObject'], 'year': int(r['timestamp'][:4]), 'measure': name,
                             'value': r['value'] / 1000 if name.endswith('_km') else r['value']})
    df = pd.DataFrame(rows).pivot_table(index=['ward', 'year'], columns='measure', values='value').reset_index()
    df.columns.name = None
    df.to_parquet(out_file(slug), index=False)
    print(slug, df.groupby('year')[list(MEASURES)].sum().round(0).iloc[[0, 5, 10, -1]].to_string(), flush=True)


if __name__ == '__main__':
    for s in sys.argv[1:] or ['london']:
        run(s)
