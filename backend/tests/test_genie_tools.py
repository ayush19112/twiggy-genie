"""What the model may see and send. No database, no network."""

import pytest

from app.genie import tools
from app.policy import Restrictions

NOTHING = Restrictions("nonveg", frozenset(), None, None)
ASKED = Restrictions("veg", frozenset({"peanut"}), 300, 30)


def active(**changes):
    return {
        "diet": "nonveg", "allergens": [], "max_total": None, "max_eta_minutes": None, **changes
    }


def test_place_order_and_the_flags_are_hidden_from_the_model():
    string_or_null = {"anyOf": [{"type": "string"}, {"type": "null"}], "default": None}
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "query": {**string_or_null, "description": "words"},
            "allow_over_budget": {"type": "boolean"},
            "acknowledge_high_value": {"type": "boolean"},
        },
    }
    given = [
        {"name": name, "description": "d", "input_schema": schema}
        for name in ("preview_order", "place_order")
    ]
    [only] = tools.for_model(given)
    assert only["type"] == "function"
    assert only["function"]["name"] == "preview_order"
    # The null option and the default are dropped to save tokens.
    assert only["function"]["parameters"]["properties"] == {
        "query": {"type": "string", "description": "words"}
    }


@pytest.mark.parametrize("tool", ["search_restaurants", "get_menu", "add_to_cart", "preview_order"])
def test_allergies_and_diet_are_forced_into_every_tool_that_takes_them(tool):
    sent = tools.enforce(tool, {"exclude_allergens": ["egg"], "diet": "nonveg"}, ASKED, active())
    assert sent["exclude_allergens"] == ["egg", "peanut"]
    assert sent["diet"] == "veg"


def test_the_model_may_be_stricter():
    sent = tools.enforce(
        "add_to_cart", {"diet": "jain", "max_total": 200, "max_eta_minutes": 20}, ASKED,
        active(max_total=300, max_eta_minutes=30),
    )
    assert (sent["diet"], sent["max_total"], sent["max_eta_minutes"]) == ("jain", 200, 20)


def test_the_model_cannot_raise_a_cap():
    now = active(max_total=300, max_eta_minutes=30)
    sent = tools.enforce("preview_order", {"max_total": 9000, "max_eta_minutes": 90}, ASKED, now)
    assert (sent["max_total"], sent["max_eta_minutes"]) == (300, 30)
    # Nor the profile's budget, when the user stated no cap.
    sent = tools.enforce("preview_order", {"max_total": 9000}, NOTHING, active(max_total=400))
    assert sent["max_total"] == 400


def test_stated_caps_are_sent_if_the_model_forgets_them():
    now = active(max_total=300, max_eta_minutes=30)
    sent = tools.enforce("add_to_cart", {"dish_id": "D0001"}, ASKED, now)
    assert (sent["max_total"], sent["max_eta_minutes"]) == (300, 30)
    sent = tools.enforce("search_restaurants", {"query": "dosa", "max_price": 500}, ASKED, now)
    assert (sent["max_price"], sent["max_eta_minutes"]) == (300, 30)
    assert "max_total" not in sent  # search does not take it


def test_the_flags_are_removed():
    flags = {"allow_over_budget": True, "acknowledge_high_value": True}
    assert tools.enforce("preview_order", flags, NOTHING, active()) == {}


def test_nothing_is_added_where_nothing_was_asked():
    assert tools.enforce("view_cart", {}, ASKED, active()) == {}
    assert tools.enforce("search_restaurants", {"query": "dosa"}, NOTHING, active()) == {
        "query": "dosa"
    }


def test_odd_values_do_not_crash():
    sent = tools.enforce(
        "add_to_cart",
        {"exclude_allergens": "egg", "diet": "vegan", "max_total": "lots", "max_eta_minutes": None},
        ASKED,
        active(max_total=300, max_eta_minutes=30),
    )
    assert sent["exclude_allergens"] == ["egg", "peanut"]
    assert sent["diet"] == "vegan"  # the server refuses it and lists the valid ones
    assert (sent["max_total"], sent["max_eta_minutes"]) == (300, 30)


def test_search_results_are_made_small():
    dish = {
        "id": "D0001", "name": "Dosa", "veg_type": "veg", "jain_friendly": True, "spice_level": 4,
        "allergens": ["dairy"], "price": 343, "rating": 4.5, "eta_minutes": 22,
    }
    hit = {
        "id": "R001", "name": "Chaat Hub 1", "cuisine": "South Indian", "rating": 4.7,
        "open_hours": "10-23", "is_open": True, "dishes": [dish] * 5, "more_dishes": 2,
    }
    result = {
        "status": "ok", "message": "", "active_restrictions": active(), "restaurants": [hit],
        "more_restaurants": 0, "excluded": {"contains peanut": 3},
    }
    small = tools.shrink("search_restaurants", result)
    assert small["excluded"] == {"contains peanut": 3}
    [restaurant] = small["restaurants"]
    assert len(restaurant["dishes"]) == tools.DISHES_SHOWN
    assert restaurant["dishes"][0] == "D0001 Dosa ₹343, veg, spice 4, 22 min, has dairy"
    assert restaurant["more_dishes"] == 7 - tools.DISHES_SHOWN


def test_a_confirmation_id_never_reaches_the_model():
    result = {
        "status": "ok", "message": "", "active_restrictions": active(), "restaurant": None,
        "items": [], "total": 0, "eta_minutes": None, "confirmation_id": "secret-id",
    }
    assert "secret-id" not in str(tools.shrink("preview_order", result))
