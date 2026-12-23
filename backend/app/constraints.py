"""Read restrictions from a chat message with plain patterns, so no model can lose them.

A missed allergy is far worse than an extra restriction, so allergy reading leans strict.
"""

import re
from dataclasses import dataclass

from app.policy import DIETS


@dataclass(frozen=True)
class Found:
    max_total: int | None  # rupees
    max_eta: int | None  # minutes
    allergens: frozenset[str]
    diet: str | None
    unclear_allergy: bool = False  # an allergy was mentioned but no food we know: ask


# --- Allergens ---

_FOODS = {
    "peanut": r"(?:pea|ground)[\s-]?nuts?|mungfali|moong ?phali",
    "tree_nut": r"tree[\s-]?nuts?|(?:cashew|walnut|hazelnut)(?:[\s-]?nut)?s?"
    r"|(?:almond|pistachio|pecan)s?|kaju|badam|pista|dry[\s-]?fruits?",
    "dairy": r"dairy|milk|lactose|paneer|cheese|curd|ghee|butter|cream|butter[\s-]?milk",
    "gluten": r"gluten|wheat|maida",
    "shellfish": r"shell[\s-]?fish|sea[\s-]?food|prawns?|shrimps?|crabs?|lobsters?",
    "soy": r"soya?|soya?[\s-]?beans?|tofu",
    "egg": r"eggs?",
}
_BARE_NUT = r"nuts?"  # means both peanut and tree nut
_ANY_FOOD = "|".join(_FOODS.values()) + "|" + _BARE_NUT

_ALLERGY_WORD = r"\ball?er(?:g\w*|y|ies)\b|\bintoleran\w*|\banaphyla\w*"

# A clause with any of these blocks every food it names.
_NEGATIVE = (
    _ALLERGY_WORD
    + r"|\b(?:no|not|never|none|nothing|without|avoid\w*|skip|hold|exclude|remove|except"
    r"|leave\b.*\bout|away from|free (?:of|from)|nahi|bina|cant|cannot|dont|doesnt|wont"
    r"|sick|reaction|sensitive)\b|n't\b"
)


def _named(clause: str) -> set[str]:
    found = set()
    # The longest names first, and each match is blanked, so "tree nuts" and "peanut"
    # are not read a second time as a bare "nut".
    for allergen, pattern in _FOODS.items():
        clause, count = re.subn(rf"\b(?:{pattern})\b", " ", clause)
        if count:
            found.add(allergen)
    if re.search(rf"\b{_BARE_NUT}\b", clause):
        found |= {"peanut", "tree_nut"}
    return found


def _allergens(text: str) -> set[str]:
    # "nutfree", "egg-less", "gluten free", "non-dairy" all become "no <food>".
    text = re.sub(rf"\b({_ANY_FOOD})[\s-]*(?:free|less)\b", r"no \1", text)
    text = re.sub(r"\bnon[\s-]*dairy\b", "no dairy", text)
    text = re.sub(r"\b(?:no|not) (?:more than|above|over)\b", " ", text)  # about money

    found = set()
    for clause in re.split(r"[.;!?\n]|\bbut\b", text):
        clause = re.sub(r"^\s*no\s*,", "", clause)  # "no, the other one" is only an answer
        if re.search(_NEGATIVE, clause):
            found |= _named(clause)
    if re.search(r"\bc(?:o)?eliac\b", text):
        found.add("gluten")
    if re.search(r"\bvegan\b", text):
        found |= {"dairy", "egg"}
    return found


# --- Diet ---

_NONVEG = r"\bnon[\s-]*veg(?:etarian|gie)?s?\b"
_DIET_WORDS = {
    "jain": r"\bjain\b",
    "veg": r"\b(?:veg|vegetarians?|veggies?|shakahari|vegan)\b|\bno meat\b",
    "eggetarian": r"\beggetarian\b",
}
_NOT_BEFORE = r"\b(?:not|isn't)\s+(?:(?:a|an|pure|strictly|only)\s+)?$"
# A negative word up to three words earlier: "no non-veg", "I don't eat non-veg".
_REFUSED_BEFORE = r"(?:\b(?:no|not|never|without|avoid|skip|dont|cant|cannot)|n't)(?:\s+\w+){0,3}\s*$"


def _diet(text: str) -> str | None:
    said = []
    for match in re.finditer(_NONVEG, text):
        refused = re.search(_REFUSED_BEFORE, text[: match.start()])
        said.append("veg" if refused else "nonveg")
    # Remove "non-veg" first, so its "veg" is not counted.
    text = re.sub(_NONVEG, " ", text)
    for diet, pattern in _DIET_WORDS.items():
        for match in re.finditer(pattern, text):
            if not re.search(_NOT_BEFORE, text[: match.start()]):
                said.append(diet)
    # DIETS is ordered strictest first.
    return min(said, key=DIETS.index, default=None)


# --- Time and money ---

_NUMBER = r"(\d+(?:\.\d+)?)"
# Each pattern with the minutes that one unit of its number is worth. Longer phrases first.
_TIMES = (
    (rf"\b\d+\s*(?:-|to)\s*{_NUMBER}\s*(?:minutes?|mins?)\b", 1),  # "30 to 45 min"
    (rf"\b{_NUMBER}\s*-?\s*(?:minutes?|mins?)\b", 1),
    (rf"\b{_NUMBER}\s*-?\s*(?:hours?|hrs?)\b", 60),
    (r"\bhalf an hour\b", 30),
    (r"\ban hour\b", 60),
)
# "within 30", but not "within 30 rupees" or "within 5 km".
_BARE_TIME = r"\b(?:within|under) (\d+)\b(?!\s*(?:rupees?|rs|inr|bucks|km|k|₹|/-)\b)"
_DELIVERY_WORD = r"\b(?:arriv|deliver|reach)\w*"

_AMOUNT = r"(\d+(?:,\d+)*(?:\.\d+)?)(\s*k\b)?"  # "300", "2,000", "1.5k"
_MONEY = (
    # "under 300", "budget is around Rs 300"
    r"\b(?:under|below|within|less than|cheaper than|not more than|no more than"
    r"|not above|not over|at most|up ?to|max(?:imum)?(?: of)?|i (?:only )?have(?: only)?"
    r"|only have|(?:budget|limit)(?: is)?(?: of| around)?)"
    r"\s*:?\s*(?:₹|rs\.?|inr)?\s*" + _AMOUNT,
    # "₹300", "Rs 300"
    r"(?:₹|\brs\b\.?|\binr\b)\s*" + _AMOUNT,
    # "300 rupees", "300 max", "300 se kam"
    _AMOUNT + r"\s*(?:₹|/-|(?:rupees?|rs|inr|bucks|max|se kam|ke andar|tak)\b)",
)
# Removed before reading money: a floor is not a cap, and these numbers are not rupees.
_NOT_MONEY = (
    r"(?<!not )(?<!no )\b(?:more than|above|over|minimum|at least)\s*(?:₹|rs\.?|inr)?\s*\d[\d,]*",
    r"\d+(?:\.\d+)?\+?\s*(?:km|stars?|people|persons?|items?)\b",
)


def _time_and_money(text: str) -> tuple[int | None, int | None]:
    """The strictest (max_total, max_eta). Times are taken out before money is read."""
    times = []
    for pattern, minutes in _TIMES:
        for match in re.finditer(pattern, text):
            number = float(match.group(1)) if match.groups() else 1
            times.append(int(number * minutes))
        text = re.sub(pattern, " ", text)

    # With no time given, "deliver within 30" means minutes. No delivery takes over
    # two hours, so "delivered under 300" is still money.
    if not times and re.search(_DELIVERY_WORD, text):
        times = [int(n) for n in re.findall(_BARE_TIME, text) if int(n) <= 120]
        if times:
            text = re.sub(_BARE_TIME, " ", text)

    for pattern in _NOT_MONEY:
        text = re.sub(pattern, " ", text)
    amounts = []
    for pattern in _MONEY:
        for number, thousands in re.findall(pattern, text):
            amounts.append(int(float(number.replace(",", "")) * (1000 if thousands else 1)))
    return min(amounts, default=None), min(times, default=None)


def read_constraints(text: str) -> Found:
    text = text.lower().replace("’", "'")  # phones type a curly apostrophe
    max_total, max_eta = _time_and_money(text)
    allergens = _allergens(text)
    return Found(
        max_total=max_total,
        max_eta=max_eta,
        allergens=frozenset(allergens),
        diet=_diet(text),
        unclear_allergy=bool(re.search(_ALLERGY_WORD, text)) and not allergens,
    )


# --- Yes ---

_YES = {
    "yes", "yes please", "confirm", "confirmed", "haan", "ha",
    "place it", "place the order", "yes place it",
}


def is_yes(text: str) -> bool:
    """Only a whole message that is a plain yes; anything longer is not."""
    if "?" in text or "？" in text:  # "yes?" asks, it does not confirm
        return False
    words = re.sub(r"[^\w\s]", "", text.lower()).split()
    return " ".join(words) in _YES
