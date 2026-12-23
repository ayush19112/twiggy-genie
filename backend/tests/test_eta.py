import pytest

from app.eta import distance_km, eta_minutes


def test_distance_to_same_point_is_zero():
    assert distance_km(12.97, 77.59, 12.97, 77.59) == 0


def test_distance_of_one_degree_of_latitude():
    assert distance_km(12.0, 77.0, 13.0, 77.0) == pytest.approx(111.19, abs=0.01)


def test_eta_is_slowest_prep_plus_travel():
    assert eta_minutes([10, 30], 5) == 45


def test_eta_rounds_up():
    assert eta_minutes([10], 0.1) == 11


def test_eta_does_not_round_up_a_whole_number():
    assert eta_minutes([10], 7) == 31


def test_eta_needs_a_dish():
    with pytest.raises(ValueError):
        eta_minutes([], 5)
