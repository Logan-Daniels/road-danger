"""Street-design measures from OpenStreetMap's history, cut to areas."""
import geopandas as gpd
from shapely.geometry import LineString, Point, box

from pipeline.infra.overpass_hist import measures


def _element(kind, geom, tags):
    pts = gpd.GeoSeries([geom], crs=27700).to_crs(4326).iloc[0]
    if kind == "node":
        return {"type": "node", "lon": pts.x, "lat": pts.y, "tags": tags}
    return {"type": "way", "tags": tags, "geometry": [{"lon": x, "lat": y} for x, y in pts.coords]}


def test_measures_cut_ways_to_each_area():
    wards = gpd.GeoDataFrame({"id": ["a"]}, geometry=[box(400000, 300000, 401000, 301000)], crs=27700)
    els = [
        _element("way", LineString([(399500, 300500), (401500, 300500)]), {"highway": "residential", "maxspeed": "20 mph"}),  # 1 km inside
        _element("way", LineString([(400500, 299500), (400500, 300500)]), {"highway": "cycleway"}),  # 0.5 km inside
        _element("node", Point(400200, 300200), {"traffic_calming": "hump"}),
        _element("node", Point(402000, 302000), {"traffic_calming": "hump"}),  # outside the area
    ]
    m = measures(els, wards)
    assert abs(m["road_km"]["a"] - 1.0) < 0.01
    assert abs(m["limit20_km"]["a"] - 1.0) < 0.01
    assert abs(m["track_km"]["a"] - 0.5) < 0.01
    assert m["calming_n"]["a"] == 1
