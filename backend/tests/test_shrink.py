"""What the model is shown of a search result."""

from app.genie import tools

HIT = {"id": "R001", "name": "A", "cuisine": "Healthy", "rating": 4.0, "dishes": [], "more_dishes": 0}


def search(restaurants):
    result = {
        "status": "ok",
        "restaurants": restaurants,
        "more_restaurants": 0,
        "excluded": {"contains gluten": 19},
    }
    return tools.shrink("search_restaurants", result)


def test_blocked_counts_are_hidden_when_something_may_be_ordered():
    # With both, the model said nothing was available although it had five restaurants.
    assert "excluded" not in search([HIT])


def test_blocked_counts_explain_an_empty_search():
    assert search([])["excluded"] == {"contains gluten": 19}


def test_results_say_that_they_passed_the_filters():
    # A dish line says "veg", so without this the model told a Jain user that none was Jain.
    assert "already passes" in search([HIT])["message"]


def test_an_empty_search_says_how_to_find_something_else():
    assert "without query" in search([])["message"]
