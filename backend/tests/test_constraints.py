import pytest

from app.constraints import Found, is_yes, read_constraints


def allergens(text):
    return read_constraints(text).allergens


def test_reads_everything_in_one_message():
    text = "something under ₹300 delivered in 30 minutes, no peanuts, I'm vegetarian"
    assert read_constraints(text) == Found(300, 30, frozenset({"peanut"}), "veg")


def test_nothing_to_read():
    assert read_constraints("something nice") == Found(None, None, frozenset(), None)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("no peanuts", {"peanut"}),
        ("No Peanut please", {"peanut"}),
        ("without dairy", {"dairy"}),
        ("a gluten-free lunch", {"gluten"}),
        ("soy free", {"soy"}),
        ("nut and dairy free", {"peanut", "tree_nut", "dairy"}),
        ("food free from gluten", {"gluten"}),
        ("I am allergic to soy", {"soy"}),
        ("allergic to soy and dairy", {"soy", "dairy"}),
        ("alergic to eggs", {"egg"}),
        ("I have an allergy to peanuts", {"peanut"}),
        ("peanuts and eggs, I'm allergic", {"peanut", "egg"}),
        ("shellfish allergy", {"shellfish"}),
        ("my allergies are milk, wheat", {"dairy", "gluten"}),
        ("I'm lactose intolerant", {"dairy"}),
        ("no peanuts or dairy", {"peanut", "dairy"}),
        ("no onion, garlic or peanuts", {"peanut"}),
        ("no added peanuts", {"peanut"}),
        ("please avoid prawns", {"shellfish"}),
        ("don't add milk", {"dairy"}),
        ("I can’t eat wheat", {"gluten"}),
        ("nothing with cashew nuts", {"tree_nut"}),
        ("nut allergy", {"peanut", "tree_nut"}),
        ("no nuts", {"peanut", "tree_nut"}),
        ("no tree nuts", {"tree_nut"}),
        ("no almonds", {"tree_nut"}),
        ("no groundnuts", {"peanut"}),
        ("no soya", {"soy"}),
        ("no shrimp", {"shellfish"}),
        ("eggless cake", {"egg"}),
        ("non-dairy dessert", {"dairy"}),
        ("I don't eat peanuts", {"peanut"}),
        ("i dont like eggs", {"egg"}),
        ("skip the peanuts", {"peanut"}),
        ("hold the egg", {"egg"}),
        ("nothing containing dairy", {"dairy"}),
    ],
)
def test_allergy_phrases(text, expected):
    assert allergens(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "peanut chikki please",
        "egg fried rice please",
        "get me a paneer butter masala",
        "no, the peanut chikki",
        "no problem. peanut chikki please",
        "no onions but add peanuts",
        "no more than 300 for the peanut chikki",
        "a coconut chutney dosa without onion",
    ],
)
def test_a_dish_mention_is_not_an_allergy(text):
    assert allergens(text) == frozenset()


@pytest.mark.parametrize(
    "text, diet",
    [
        ("vegetarian dinner", "veg"),
        ("I am veg", "veg"),
        ("i'm veg", "veg"),
        ("I’m pure veg", "veg"),
        ("veg only", "veg"),
        ("only veg please", "veg"),
        ("veg food", "veg"),
        ("veg", "veg"),
        ("jain food", "jain"),
        ("I am eggetarian", "eggetarian"),
        ("non-veg", "nonveg"),
        ("nonveg biryani", "nonveg"),
        ("non veg food", "nonveg"),
        ("I am non-vegetarian", "nonveg"),
        ("I am vegetarian, my friend is non-veg", "veg"),
        ("vegetarian, jain", "jain"),
        ("veg biryani", None),
        ("egg fried rice please", None),
        ("I am not vegetarian", None),
        ("I'm not a vegetarian", None),
        ("not pure veg", None),
    ],
)
def test_diet(text, diet):
    assert read_constraints(text).diet == diet


@pytest.mark.parametrize(
    "text, total, eta",
    [
        ("under ₹300", 300, None),
        ("below 300", 300, None),
        ("within 300", 300, None),
        ("less than 300", 300, None),
        ("max 300", 300, None),
        ("no more than 300", 300, None),
        ("my budget is Rs. 450", 450, None),
        ("Rs 300", 300, None),
        ("300 rupees", 300, None),
        ("under 2,000", 2000, None),
        ("under 1.5k", None, None),
        ("within 30 minutes", None, 30),
        ("under 45 mins", None, 45),
        ("in 20 min", None, 20),
        ("less than 30-40 minutes", None, 40),
        ("within 30 to 40 minutes", None, 40),
        ("under 300 in 30 minutes", 300, 30),
        ("₹300 30 mins", 300, 30),
        ("within 1 hour", None, None),
        ("under 5 km", None, None),
        ("order 10 paneer biryanis", None, None),
        ("under 500, actually under 300", 300, None),
    ],
)
def test_money_and_time(text, total, eta):
    found = read_constraints(text)
    assert (found.max_total, found.max_eta) == (total, eta)


@pytest.mark.parametrize(
    "text",
    ["yes", "Yes!", " yes please. ", "Yes, please", "CONFIRM", "confirmed", "haan", "ha",
     "place it", "Place the order", "yes, place it"],
)
def test_yes(text):
    assert is_yes(text)


@pytest.mark.parametrize(
    "text",
    ["yes but make it two", "no", "", "yesterday", "don't place it", "ok", "yes no",
     "yes?", "place it?", "yes? no"],
)
def test_not_yes(text):
    assert not is_yes(text)
