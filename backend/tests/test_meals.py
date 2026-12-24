import pytest

from app.meals import filter_words, matches, matches_name


def match(query, dish, restaurant="Green Leaf", cuisine="South Indian"):
    return matches(query, dish, restaurant, cuisine)


@pytest.mark.parametrize(
    "dish",
    ["Gulab Jamun", "Rasmalai", "Fruit Custard", "Chocolate Brownie", "Peanut Chikki (Large)"],
)
def test_desserts(dish):
    for word in ("dessert", "desserts", "Sweet", "sweets"):
        assert match(word, dish)
    assert not match("lunch", dish)
    assert not match("dinner", dish)
    assert not match("breakfast", dish)


@pytest.mark.parametrize(
    "dish",
    ["Masala Dosa", "Mysore Masala Dosa (Combo)", "Idli Sambar", "Medu Vada", "Rava Upma",
     "Aloo Paratha (Special)", "Chole Bhature"],
)
def test_breakfast(dish):
    assert match("breakfast", dish)


def test_lunch_and_dinner_are_anything_but_dessert():
    assert match("lunch", "Paneer Biryani")
    assert match("dinner", "Masala Dosa")
    assert not match("breakfast", "Paneer Biryani")
    assert not match("dessert", "Paneer Biryani")


def test_plain_words_search_dish_restaurant_and_cuisine():
    assert match("Paneer Biryani", "Paneer Biryani (Large)")
    assert match("green leaf", "Rasmalai")
    assert match("south indian", "Rasmalai")
    assert not match("biryani", "Rasmalai")


def test_meal_word_with_other_words():
    assert match("south indian breakfast", "Idli Sambar")
    assert not match("chinese breakfast", "Idli Sambar")
    assert match("south indian dessert", "Rasmalai")


def test_all_words_must_be_in_the_same_field():
    assert not match("chicken biryani", "Chicken Kathi Roll", "Biryani Express 93")
    assert not match("green dosa", "Masala Dosa", "Green Leaf")
    assert match("biryani express 93", "Chicken Kathi Roll", "Biryani Express 93")


def test_matches_name_looks_at_the_dish_only():
    assert matches_name("chicken biryani", "Hyderabadi Chicken Biryani")
    assert matches_name("biryani dinner", "Egg Biryani")
    assert not matches_name("biryani", "Rasmalai")


def test_filter_words():
    assert filter_words("Spicy vegetarian dosas") == ["spicy", "vegetarian"]
    assert filter_words("masala dosa") == []


def test_empty_query_matches_everything():
    assert match("", "Rasmalai")


@pytest.mark.parametrize(
    "query, dish, cuisine",
    [
        ("biryanis", "Paneer Biryani", "North Indian"),
        ("chinese food", "Veg Manchurian", "Chinese"),
        ("something sweet", "Rasmalai", "North Indian"),
        ("light lunch", "Quinoa Salad", "Healthy"),
        ("a biryani!", "Paneer Biryani", "North Indian"),
        ("the dosas.", "Masala Dosa", "South Indian"),
    ],
)
def test_punctuation_plurals_and_filler_words(query, dish, cuisine):
    assert match(query, dish, cuisine=cuisine)
