"""Read restrictions from a chat message with plain patterns, so no model can lose them.

A missed allergy is far worse than an extra restriction, so allergy reading leans strict.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.policy import DIETS


@dataclass(frozen=True)
class Found:
    max_total: int | None  # rupees
    max_eta: int | None  # minutes
    allergens: frozenset[str]
    diet: str | None
    unclear_allergy: bool = False  # an allergy was mentioned but no food we know: ask
    unknown_food: bool = False  # the allergy names a food we cannot filter, such as sesame


# --- Allergens ---

_FOODS = {
    "peanut": r"(?:pea|ground)[\s-]?nuts?|mungfali|moong ?phali",
    "tree_nut": r"tree[\s-]?nuts?|(?:cashew|walnut|hazelnut)(?:[\s-]?nut)?s?"
    r"|(?:almond|pistachio|pecan)s?|kaju|badam|pista|dry[\s-]?fruits?",
    "dairy": r"dairy|milk|lactose|paneer|cheese|curd|ghee|butter|cream|butter[\s-]?milk|yogh?urt|doodh",
    "gluten": r"gluten|wheat|maida",
    "shellfish": r"shell[\s-]?fish|sea[\s-]?food|prawns?|shrimps?|crabs?|lobsters?|jhinga",
    "soy": r"soya?|soya?[\s-]?beans?|tofu",
    "egg": r"eggs?|anda",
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


def _only_foods(text: str) -> bool:
    """True if there is nothing here but food names and the words that join them."""
    joins = r"\b(?:and|or|please)\b|[\s,&/]"
    return not re.sub(rf"\b(?:{_ANY_FOOD})\b|{joins}", "", text)


# "a sesame allergy", but not "an allergy", "my allergies" or "a bad allergy"
_NAMED_ALLERGY = (
    r"\b(?!(?:an?|any|my|the|this|that|some|food|have|has|got|with|and|or|bad|severe|serious|no"
    r"|of|is|are|for|about|our|his|her|their|its|mild|strong)\b)\w+[\s-]+aller(?:gy|gies)\b"
)

# Words that can follow a list of foods without being one.
_NOT_A_FOOD = {"please", "pls", "thanks", "ok", "only", "so", "also"}


def _partly_understood(text: str) -> bool:
    """True if a list after "allergic to" has an item we do not know."""
    for rest in re.findall(r"\b(?:all?ergic|intolerant) to\b([^.;!?\n]*)", text):
        for item in re.split(r"[,&/]|\band\b|\bor\b", rest):
            words = set(re.findall(r"\w+", item))
            if words <= _NOT_A_FOOD or re.search(r"\d", item):  # an empty item too
                continue
            if not _named(item):
                return True
    return False


# "no allergies", "I'm not allergic to anything". Not if an exception can follow, such as
# "no allergies but peanuts": then the words are read as an allergy, like before.
_NO_ALLERGY = (
    r"(?:\b(?:no|zero|without|not any|(?:don'?t|do not|haven'?t|have not) (?:have|got)(?: any| an)?)"
    r" (?:(?:any|known|food|other) )*aller(?:gy|gies)(?: to anything)?"
    r"|(?:\bnot|\bnever|n't) allergic(?: to (?:anything|any foods?))?"
    r"|\ballergic to (?:nothing|none))\b"
    r"(?![\s,-]*(?:to|but|just|only|except|other than|apart|besides|aside|bar)\b)"
)
# "something that suits my allergies" points at the ones we already have.
_MY_ALLERGIES = (
    r"\b(?:suits?|fits?|for|with|given|match(?:es)?|respects?|considering|remember|know|around)"
    r" my (?:food )?aller(?:gy|gies)\b(?!\s*(?::|=|-|(?:are|is|to|include\w*)\b))"
)


def _without_no_allergy(text: str, allergies_known: bool) -> str:
    text = re.sub(_NO_ALLERGY, " ", text)
    return re.sub(_MY_ALLERGIES, " ", text) if allergies_known else text


# "remove the paneer" is about a dish, if the cart has one with that name.
_TAKE_OUT = r"\b(?:remove|skip|hold|swap|replace|change|not the)\b"
# But "remove the paneer, I can't have it" is about the person.
_ABOUT_THE_PERSON = (
    r"\b(?:cant|cannot|can't|can not|sick|reaction|sensitive|avoid"
    r"|(?:dont|don't|do not|never) (?:eat|have|take|like))\b"
)


def _without_cart_dishes(text: str, cart_dishes: Iterable[str]) -> str:
    """Blank the foods that only say which dish to take out of the cart."""
    if re.search(f"{_ALLERGY_WORD}|{_ABOUT_THE_PERSON}", text):
        return text
    names = " ".join(cart_dishes).lower()

    def blank(food: re.Match) -> str:
        in_cart = re.search(rf"\b{re.escape(food.group().removesuffix('s'))}", names)
        return " " if in_cart else food.group()

    # Up to the end of that part of the sentence, or the next negative word.
    return re.sub(
        rf"({_TAKE_OUT})((?:(?!{_NEGATIVE})[^,.;!?\n])*)",
        lambda part: part.group(1) + re.sub(rf"\b(?:{_ANY_FOOD})\b", blank, part.group(2)),
        text,
    )


def _allergens(text: str) -> set[str]:
    # "nutfree", "egg-less", "gluten free", "non-dairy" all become "no <food>".
    text = re.sub(rf"\b({_ANY_FOOD})[\s-]*(?:free|less)\b", r"no \1", text)
    text = re.sub(r"\bnon[\s-]*dairy\b", "no dairy", text)
    text = re.sub(r"\b(?:no|not) (?:more than|above|over)\b", " ", text)  # about money

    found = set()
    allergy_without_food = False
    for clause in re.split(r"[.;!?\n]|\bbut\b", text):
        # "no, the other one" is only an answer, but "no, peanuts" rules peanuts out.
        answer = re.match(r"\s*no\s*,", clause)
        if answer and not _only_foods(clause[answer.end() :]):
            clause = clause[answer.end() :]
        if re.search(_NEGATIVE, clause):
            found |= _named(clause)
        if re.search(_ALLERGY_WORD, clause) and not _named(clause):
            allergy_without_food = True
    # "I'm allergic. Peanuts.": the food is in another clause, so block every one named.
    if allergy_without_food:
        found |= _named(text)
    if re.search(r"\bc(?:o)?eliac\b", text):
        found.add("gluten")
    if re.search(r"\bvegan\b", text):
        found |= {"dairy", "egg"}
    return found


# --- Diet ---

_NONVEG = r"\bnon[\s-]*veg(?:etarian|gie)?s?\b"
_DIET_WORDS = {
    "jain": r"\bjain\b",
    "veg": r"\b(?:veg|vegetarians?|veggies?|shakahari|vegan)\b"
    r"|\b(?:no|don'?t eat|do not eat) meat\b",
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
    r"|not above|not over|at most|up ?to|max(?:imum)?(?: of)?|(?:budget|limit)(?: is)?(?: of| around)?)"
    r"\s*:?\s*(?:₹|rs\.?|inr)?\s*" + _AMOUNT,
    # "i have 300": two digits or "2k", so "I have 2 kids" sets no cap
    r"\b(?:i (?:only )?have|only have)(?: only)?\s*(?:₹|rs\.?|inr)?\s*"
    r"(?=\d\d|\d,|\d(?:\.\d+)?\s*k\b)" + _AMOUNT,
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

    # With no time given, "deliver within 30" means minutes. From 100 up it is money,
    # so "delivery under 100" is a price cap.
    def take_minutes(match):
        if int(match.group(1)) >= 100:
            return match.group()  # left in place, to be read as money
        times.append(int(match.group(1)))
        return " "

    if not times and re.search(_DELIVERY_WORD, text):
        text = re.sub(_BARE_TIME, take_minutes, text)

    for pattern in _NOT_MONEY:
        text = re.sub(pattern, " ", text)
    amounts = []
    for pattern in _MONEY:
        for number, thousands in re.findall(pattern, text):
            amounts.append(int(float(number.replace(",", "")) * (1000 if thousands else 1)))
    return min(amounts, default=None), min(times, default=None)


def read_constraints(
    text: str, cart_dishes: Iterable[str] = (), allergies_known: bool = False
) -> Found:
    """cart_dishes: names of the dishes in the cart. allergies_known: we already have some."""
    text = text.lower().replace("’", "'")  # phones type a curly apostrophe
    text = text.replace("peanutbutter", "peanut butter")
    # "nothing above 300" and "don't go over 300" are caps.
    text = re.sub(r"\b(?:nothing|don'?t go|do not go) (?:above|over)\b", "not above", text)
    max_total, max_eta = _time_and_money(text)
    text = _without_no_allergy(text, allergies_known)
    text = _without_cart_dishes(text, cart_dishes)
    allergens = _allergens(text)
    partly_understood = _partly_understood(text)
    return Found(
        max_total=max_total,
        max_eta=max_eta,
        allergens=frozenset(allergens),
        diet=_diet(text),
        unclear_allergy=partly_understood
        or (bool(re.search(_ALLERGY_WORD, text)) and not allergens),
        unknown_food=partly_understood
        or (not allergens and bool(re.search(_NAMED_ALLERGY, text))),
    )


def read_allergy_answer(text: str, cart_dishes: Iterable[str] = ()) -> Found:
    """The answer to "which food are you allergic to?". There "peanuts" alone is an allergy."""
    lowered = text.lower().strip()
    none = re.match(r"(?:no|none|nope|nothing|nahi)(?: of (?:these|those|them))?\s*(?:[,.!]|$)", lowered)
    if none:
        rest = lowered[none.end() :]
        # "no, just peanuts" names one after all. "no, a paneer tikka please" is a new request.
        if not _named(rest) or not _only_foods(re.sub(r"\b(?:just|only)\b", "", rest)):
            return read_constraints(rest, cart_dishes)
        text = rest
    elif re.search(_NO_ALLERGY, lowered):
        return read_constraints(text, cart_dishes)
    return read_constraints(f"allergic to {text}", cart_dishes)


# --- Yes ---

_YES = {
    "yes", "yes please", "confirm", "confirmed", "haan", "ha",
    "place it", "place the order", "yes place it",
    "yes place the order", "yes confirm",
}


def is_yes(text: str) -> bool:
    """Only a whole message that is a plain yes; anything longer is not."""
    # Only . , ! are dropped, so "yes?" or a thumbs-down after "yes" is not a yes.
    words = re.sub(r"[.,!]", " ", text.lower()).split()
    return " ".join(words) in _YES
