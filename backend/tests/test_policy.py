import pytest

from app.models import Dish
from app.policy import (
    ALLERGENS,
    DIETS,
    Restrictions,
    blocked_reason,
    is_high_value,
    over_budget,
    tighten,
    too_slow,
)


def dish(veg_type="veg", jain_friendly=False, allergens=()):
    return Dish(
        id="D1",
        restaurant_id="R1",
        name="Test Dish",
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        spice_level=1,
        allergens=frozenset(allergens),
        price=100,
        prep_minutes=10,
        rating=4.0,
    )


def rules(diet="nonveg", allergens=(), max_total=None, max_eta=None):
    return Restrictions(diet, frozenset(allergens), max_total, max_eta)


def test_constants():
    assert DIETS == ("jain", "veg", "eggetarian", "nonveg")
    assert ALLERGENS == {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}


@pytest.mark.parametrize(
    "diet, veg_type, jain_friendly, allowed",
    [
        ("jain", "veg", True, True),
        ("jain", "veg", False, False),
        ("jain", "egg", False, False),
        ("jain", "egg", True, False),
        ("jain", "nonveg", False, False),
        ("jain", "nonveg", True, False),
        ("veg", "veg", True, True),
        ("veg", "veg", False, True),
        ("veg", "egg", False, False),
        ("veg", "nonveg", False, False),
        ("eggetarian", "veg", True, True),
        ("eggetarian", "veg", False, True),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "nonveg", False, False),
        ("nonveg", "veg", True, True),
        ("nonveg", "veg", False, True),
        ("nonveg", "egg", False, True),
        ("nonveg", "nonveg", False, True),
    ],
)
def test_diet(diet, veg_type, jain_friendly, allowed):
    reason = blocked_reason(dish(veg_type, jain_friendly), rules(diet))
    assert (reason is None) == allowed


def test_allergen_overlap_blocks_and_names_the_allergen():
    reason = blocked_reason(dish(allergens=["dairy", "peanut"]), rules(allergens=["peanut"]))
    assert "peanut" in reason
    assert "dairy" not in reason


def test_no_allergen_overlap_is_allowed():
    assert blocked_reason(dish(allergens=["dairy"]), rules(allergens=["peanut"])) is None


@pytest.mark.parametrize("bad", [{"diet": "vegan"}, {"allergens": ["fish"]}])
def test_restrictions_reject_unknown_values(bad):
    with pytest.raises(ValueError):
        rules(**bad)


def test_tighten_makes_diet_stricter():
    assert tighten(rules("nonveg"), diet="veg").diet == "veg"


def test_tighten_cannot_loosen_diet():
    assert tighten(rules("jain"), diet="nonveg").diet == "jain"


def test_tighten_only_adds_allergens():
    r = tighten(rules(allergens=["dairy"]), allergens=["soy"])
    assert r.allergens == {"dairy", "soy"}
    assert tighten(r).allergens == {"dairy", "soy"}


def test_tighten_replaces_given_caps_and_keeps_others():
    r = rules(max_total=300, max_eta=30)
    assert tighten(r, max_total=500) == rules(max_total=500, max_eta=30)
    assert tighten(r, max_eta=20) == rules(max_total=300, max_eta=20)


@pytest.mark.parametrize("bad", [{"diet": "vegan"}, {"allergens": ["fish"]}])
def test_tighten_rejects_unknown_values(bad):
    with pytest.raises(ValueError):
        tighten(rules(), **bad)


def test_restrictions_copy_the_allergens_passed_in():
    passed = {"dairy"}
    r = Restrictions("veg", passed, None, None)
    passed.add("fish")
    assert r.allergens == frozenset({"dairy"})
    assert isinstance(r.allergens, frozenset)


def test_limits_allow_the_exact_value():
    r = rules(max_total=300, max_eta=30)
    assert (over_budget(300, r), over_budget(301, r)) == (False, True)
    assert (too_slow(30, r), too_slow(31, r)) == (False, True)
    assert (is_high_value(2000), is_high_value(2001)) == (False, True)


def test_no_limit_allows_anything():
    assert not over_budget(10**9, rules())
    assert not too_slow(10**9, rules())
