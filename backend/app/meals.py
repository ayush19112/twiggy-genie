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

# Words that belong in another argument of the search, not in the query.
_FILTER_WORDS = {"vegetarian", "vegan", "veg", "nonveg", "eggetarian", "jain", "spicy", "mild", "free"}


def filter_words(query: str) -> list[str]:
    """The words of the query that are a diet, a taste or an allergy, not a name."""
    words = re.findall(r"\w+", query.lower())
    return [word for word in words if word.removesuffix("s") in _FILTER_WORDS]


def matches_name(query: str, dish_name: str) -> bool:
    return _fits(query, dish_name, dish_name)


def matches(query: str, dish_name: str, restaurant_name: str, cuisine: str) -> bool:
    """All words must fit in one field, so "chicken biryani" does not find a chicken roll
    at "Biryani Express"."""
    return any(_fits(query, dish_name, field) for field in (dish_name, restaurant_name, cuisine))


def _fits(query: str, dish_name: str, field: str) -> bool:
    """Every word must fit: a meal word by its rule for the dish, any other if it is in field."""
    text = field.lower()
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
