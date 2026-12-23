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
        ("veg biryani", "veg"),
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
        ("under 1.5k", 1500, None),
        ("within 30 minutes", None, 30),
        ("under 45 mins", None, 45),
        ("in 20 min", None, 20),
        ("less than 30-40 minutes", None, 40),
        ("within 30 to 40 minutes", None, 40),
        ("under 300 in 30 minutes", 300, 30),
        ("₹300 30 mins", 300, 30),
        ("within 1 hour", None, 60),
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
     "yes?", "place it?", "yes? no", "yes？"],
)
def test_not_yes(text):
    assert not is_yes(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("I cannot tolerate dairy", {"dairy"}),
        ("I don't take milk", {"dairy"}),
        ("never give me peanuts", {"peanut"}),
        ("please don't include nuts", {"peanut", "tree_nut"}),
        ("leave out the nuts", {"peanut", "tree_nut"}),
        ("stay away from nuts", {"peanut", "tree_nut"}),
        ("peanuts are a no", {"peanut"}),
        ("no, peanuts are not ok", {"peanut"}),
        ("bina peanut ke", {"peanut"}),
        ("peanuts nahi chahiye", {"peanut"}),
        ("sensitive to gluten", {"gluten"}),
        ("peanuts make me sick", {"peanut"}),
        ("nutfree", {"peanut", "tree_nut"}),
        ("glutenfree pasta", {"gluten"}),
        ("dairyfree", {"dairy"}),
        ("egg-less cake", {"egg"}),
        ("nut-less", {"peanut", "tree_nut"}),
        ("no seafood", {"shellfish"}),
        ("no paneer, cheese or curd", {"dairy"}),
        ("no ghee, butter, cream or buttermilk", {"dairy"}),
        ("no maida", {"gluten"}),
        ("no tofu or soybeans", {"soy"}),
        ("no soybean", {"soy"}),
        ("no kaju, badam or pista", {"tree_nut"}),
        ("no pecans or dry fruits", {"tree_nut"}),
        ("no dry fruit", {"tree_nut"}),
        ("mungfali nahi", {"peanut"}),
        ("bina moongphali", {"peanut"}),
        ("I am celiac", {"gluten"}),
        ("coeliac friendly lunch", {"gluten"}),
    ],
)
def test_wider_allergy_wording(text, expected):
    assert allergens(text) == expected


@pytest.mark.parametrize(
    "text",
    ["paneer butter masala", "a plain paneer butter masala please", "free delivery on peanut chikki",
     "no more than 300 for a paneer roll", "not more than 300 for the peanut chikki"],
)
def test_wider_wording_blocks_nothing(text):
    assert allergens(text) == frozenset()


@pytest.mark.parametrize(
    "text, unclear",
    [
        ("allergic to penuts", True),
        ("I am allergic to sesame", True),
        ("I have an allery", True),
        ("I'm lactose intolerant", False),
        ("nut allergy", False),
        ("no peanuts", False),
        ("something nice", False),
    ],
)
def test_unclear_allergy(text, unclear):
    assert read_constraints(text).unclear_allergy is unclear


@pytest.mark.parametrize(
    "text, diet",
    [
        ("no non-veg", "veg"),
        ("I don't eat non-veg", "veg"),
        ("no peanuts, non veg is fine", "nonveg"),
        ("veggies please", "veg"),
        ("veggie burger", "veg"),
        ("shakahari khana", "veg"),
        ("we are vegetarians", "veg"),
        ("no meat", "veg"),
        ("I'm vegan", "veg"),
    ],
)
def test_wider_diet_wording(text, diet):
    assert read_constraints(text).diet == diet


def test_vegan_also_rules_out_dairy_and_egg():
    assert allergens("I'm vegan") == {"dairy", "egg"}


@pytest.mark.parametrize(
    "text, total, eta",
    [
        ("300 max", 300, None),
        ("not more than 300", 300, None),
        ("not above 300", 300, None),
        ("cheaper than 300", 300, None),
        ("limit 300", 300, None),
        ("i only have 300", 300, None),
        ("budget is around 300", 300, None),
        ("under 2k", 2000, None),
        ("300 se kam", 300, None),
        ("300 ke andar", 300, None),
        ("300 tak", 300, None),
        ("more than 300", None, None),
        ("more than Rs 300", None, None),
        ("minimum 300", None, None),
        ("in half an hour", None, 30),
        ("in an hour", None, 60),
        ("within 2 hours", None, 120),
        ("30 to 45 min", None, 45),
        ("deliver within 30", None, 30),
        ("it should arrive under 45", None, 45),
        ("delivered under 300", 300, None),
        ("deliver under 100 rupees", 100, None),
        ("within 30", 30, None),
        ("under 300 delivered in 30 minutes", 300, 30),
        ("max 20 items", None, None),
        ("4 stars under 300", 300, None),
    ],
)
def test_wider_money_and_time(text, total, eta):
    found = read_constraints(text)
    assert (found.max_total, found.max_eta) == (total, eta)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("I'm allergic. Peanuts and eggs.", {"peanut", "egg"}),
        ("Any allergies? Peanuts.", {"peanut"}),
        ("I am allergic to e.g. peanuts", {"peanut"}),
        ("no, peanuts", {"peanut"}),
        ("no,peanuts", {"peanut"}),
        ("no, peanuts and eggs please", {"peanut", "egg"}),
        ("no yogurt", {"dairy"}),
        ("no yoghurt", {"dairy"}),
        ("doodh nahi", {"dairy"}),
        ("no peanutbutter", {"peanut", "dairy"}),
        ("no anda", {"egg"}),
        ("no jhinga", {"shellfish"}),
    ],
)
def test_allergy_across_clauses_and_more_words(text, expected):
    assert allergens(text) == expected


@pytest.mark.parametrize(
    "text", ["allergic to penuts and dairy", "allergic to peanuts and sesame"]
)
def test_a_partly_understood_list_is_unclear(text):
    assert read_constraints(text).unclear_allergy


@pytest.mark.parametrize(
    "text, total, eta",
    [
        ("deliver within 45, under 200", 200, 45),
        ("deliver something under 100", 100, None),
        ("delivery under 100", 100, None),
        ("I have 2 kids", None, None),
        ("I have 300", 300, None),
        ("i only have 2k", 2000, None),
        ("nothing above 300", 300, None),
        ("don't go over 300", 300, None),
    ],
)
def test_bare_numbers_and_more_caps(text, total, eta):
    found = read_constraints(text)
    assert (found.max_total, found.max_eta) == (total, eta)


def test_not_eating_meat_is_veg():
    assert read_constraints("I don't eat meat").diet == "veg"


@pytest.mark.parametrize(
    "text", ["yes \U0001F44E", "yes \u274c", "yes \u2753", "yes\u061f"]
)
def test_other_symbols_are_not_yes(text):
    assert not is_yes(text)


@pytest.mark.parametrize(
    "text, unclear",
    [
        ("I am allergic to soy, under 300", False),
        ("allergic to peanuts, please", False),
        ("allergic to penuts and dairy", True),
        ("allergic to peanuts and sesame", True),
    ],
)
def test_filler_and_numbers_are_not_unknown_foods(text, unclear):
    assert read_constraints(text).unclear_allergy is unclear
