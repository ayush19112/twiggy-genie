"""An empty search names the rule that ruled the dishes out."""

from collections import Counter

from app.search import empty_message


def test_the_reason_is_in_the_message():
    # With the counts only, Genie said a closed restaurant did not exist.
    message = empty_message("Delhi", Counter({"restaurant is closed": 25}))
    assert message == "nothing in Delhi matches and may be ordered (25 dishes: restaurant is closed)"


def test_the_biggest_reason_comes_first():
    message = empty_message("Delhi", Counter({"contains soy": 2, "not allowed on a veg diet": 9}))
    assert message.index("veg diet") < message.index("contains soy")


def test_nothing_of_that_name():
    assert empty_message("Delhi", Counter()) == "nothing in Delhi matches and may be ordered"
