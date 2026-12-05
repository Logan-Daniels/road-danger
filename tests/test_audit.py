"""The data audit's helpers."""
from pipeline.audit import ordered_subset, poisson_p


def test_poisson_p():
    assert poisson_p(10, 10) > 0.9         # what was expected
    assert poisson_p(40, 10) < 0.001       # four times the expectation
    assert poisson_p(5, 0) == 1.0          # nothing to test against


def test_ordered_subset():
    allowed = ["Pedestrian", "Cyclist", "Motorcyclist", "Car occupant", "Other"]
    assert ordered_subset(["Pedestrian", "Car occupant"], allowed)
    assert not ordered_subset(["Car occupant", "Pedestrian"], allowed)
    assert not ordered_subset(["Pedestrian", "Tram"], allowed)
