"""The exposure maths behind the road-by-road rates."""
import numpy as np

from pipeline.common.exposure import aadf_to_mkm, eb_rates


def test_aadf_to_vehicle_km():
    # 1,000 vehicles a day over 1 km for a year is 365,000 vehicle-km, or 0.365 million
    assert np.isclose(aadf_to_mkm(1000, 1.0), 0.365)


def test_empirical_bayes_pulls_quiet_stretches_toward_the_pooled_rate():
    counts = np.array([3, 30, 20, 25, 0])
    exposure = np.array([0.5, 100, 100, 100, 0])  # one quiet stretch with three crashes, three busy ones, one with no traffic
    raw = counts[:4] / exposure[:4]
    eb = eb_rates(counts, exposure)
    pooled = counts[:4].sum() / exposure[:4].sum()
    assert eb[0] < raw[0] and eb[0] > pooled            # shrunk a long way, but not past the pooled rate
    assert abs(eb[1] - raw[1]) < abs(eb[0] - raw[0])    # busy stretches move far less
    assert np.isnan(eb[4])                              # no exposure, no rate


def test_empirical_bayes_scale():
    counts, exposure = np.array([2, 8, 5]), np.array([10.0, 20.0, 15.0])
    assert np.allclose(eb_rates(counts, exposure, scale=100), eb_rates(counts, exposure) * 100)
