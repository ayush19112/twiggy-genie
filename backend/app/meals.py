"""Meal words. Dishes have no category field, so they are mapped by dish name."""

import re

_DESSERTS = ("Gulab Jamun", "Rasmalai", "Fruit Custard", "Chocolate Brownie", "Peanut Chikki")
# "Dosa" is matched anywhere, so "Masala Dosa" and "Mysore Masala Dosa" both count.
_BREAKFAST = ("Dosa", "Idli Sambar", "Medu Vada", "Rava Upma", "Aloo Paratha", "Chole Bhature")


def _is_dessert(dish_name: str) -> bool:
    # startswith, because names carry a size: "Rasmalai (Large)".
    return dish_name.startswith(_DESSERTS)


def _is_breakfast(dish_name: str) -> bool:
    return any(name in dish_name for name in _BREAKFAST)


def _is_main(dish_name: str) -> bool:
    return not _is_dessert(dish_name)


_MEAL_WORDS = {
    "dessert": _is_dessert,
    "sweet": _is_dessert,
    "lunch": _is_main,
    "dinner": _is_main,
    "breakfast": _is_breakfast,
}

# Words that say nothing about which dish.
_FILLER = {"food", "something", "light", "a", "the"}


def matches(query: str, dish_name: str, restaurant_name: str, cuisine: str) -> bool:
    """Every word of the query must fit: a meal word by its rule, any other word by text."""
    text = f"{dish_name} {restaurant_name} {cuisine}".lower()
    for word in re.findall(r"\w+", query.lower()):  # \w+ drops punctuation
        if word in _FILLER:
            continue
        word = word.removesuffix("s")  # "biryanis" finds "Biryani"
        rule = _MEAL_WORDS.get(word)
        if rule:
            if not rule(dish_name):
                return False
        elif word not in text:
            return False
    return True
