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


# --- Allergens ---

# Word pattern -> allergens it stands for. The longer "tree nut" and "cashew nut" come
# before the bare "nut", so they are not also read as peanut.
_WORDS = {
    r"tree[\s-]?nuts?": {"tree_nut"},
    r"(?:cashew|almond|walnut|hazelnut|pistachio)(?:[\s-]?nut)?s?": {"tree_nut"},
    r"(?:pea|ground)[\s-]?nuts?": {"peanut"},
    r"nuts?": {"peanut", "tree_nut"},
    r"dairy|milk|lactose": {"dairy"},
    r"gluten|wheat": {"gluten"},
    r"shell[\s-]?fish|prawns?|shrimps?|crabs?|lobsters?": {"shellfish"},
    r"soya?": {"soy"},
    r"eggs?": {"egg"},
}
_TERM = r"\b(?:" + "|".join(_WORDS) + r")\b"

# If one of these appears anywhere, every allergen named in the message counts.
_ALLERGY_WORD = r"\ball?erg|\bintoleran"

# After one of these, every allergen named up to the end of the sentence (or "but") counts.
_AVOID = (
    r"\b(?:no(?!\s*[,.!?]| more than| problem| worries)"  # not "no, ..." or "no more than 300"
    r"|without|avoid|skip|hold the|free (?:of|from)|nothing (?:with|containing)"
    r"|(?:don'?t|do not) (?:want|add|use|put|eat|like|have|give)"
    r"|(?:can'?t|cannot|can not) (?:eat|have))\b"
)
_END = r"[.;!?\n]|\bbut\b"

# "peanut free", "nut and dairy-free"
_FREE = rf"(?:{_TERM}\s*(?:,|and|or|&|/)\s*)*{_TERM}[\s-]*free\b"

# Single words that rule an allergen out by themselves.
_ONE_WORD = {r"\beggless\b": "egg", r"\bnon[\s-]*dairy\b": "dairy"}


def _named(text: str) -> set[str]:
    found = set()
    for match in re.finditer(_TERM, text):
        for pattern, allergens in _WORDS.items():
            if re.fullmatch(pattern, match.group()):
                found |= allergens
                break
    return found


def _allergens(text: str) -> frozenset[str]:
    if re.search(_ALLERGY_WORD, text):
        return frozenset(_named(text))
    found = set()
    for cue in re.finditer(_AVOID, text):
        found |= _named(re.split(_END, text[cue.end():])[0])
    for phrase in re.finditer(_FREE, text):
        found |= _named(phrase.group())
    for pattern, allergen in _ONE_WORD.items():
        if re.search(pattern, text):
            found.add(allergen)
    return frozenset(found)


# --- Diet ---

_NONVEG = r"\bnon[\s-]*veg(?:etarian)?\b"
_DIET_PHRASES = {
    "jain": r"\bjain\b",
    "veg": (
        r"\bvegetarian\b|\bpure[\s-]veg\b|\bveg[\s-]only\b|\bonly veg\b|\bveg food\b"
        r"|\b(?:i am|i'm|im) (?:a )?veg\b"
        r"|^\s*veg(?: please)?[.!]*\s*$"  # the whole reply is "veg"
    ),
    "eggetarian": r"\beggetarian\b",
}
_NOT_BEFORE = r"\b(?:not|isn't)\s+(?:(?:a|an|strictly|only)\s+)?$"


def _says(pattern: str, text: str) -> bool:
    """True if the phrase appears at least once without "not" in front of it."""
    return any(
        not re.search(_NOT_BEFORE, text[: match.start()])
        for match in re.finditer(pattern, text)
    )


def _diet(text: str) -> str | None:
    nonveg = _says(_NONVEG, text)
    # Remove "non-veg" first, so "non veg food" is not also read as "veg food".
    rest = re.sub(_NONVEG, " ", text)
    said = [diet for diet, pattern in _DIET_PHRASES.items() if _says(pattern, rest)]
    if nonveg:
        said.append("nonveg")
    # DIETS is ordered strictest first.
    return min(said, key=DIETS.index, default=None)


# --- Money and time ---

_TIME = r"(?:mins?|minutes?|hours?|hrs?)\b"
# A whole number that is not a time, a range of times, a distance, a count or "1.5k".
_AMOUNT = (
    r"(\d+(?:,\d+)*)(?!,?\d)"
    rf"(?!(?:\.\d+)?\s*(?:k\b|-?\s*(?:{_TIME}|(?:km|stars?|people|items?)\b)"
    rf"|(?:-|to)\s*\d+\s*-?\s*{_TIME}))"
)
_MONEY = (
    # "under 300", "max Rs. 300"
    r"\b(?:under|below|within|less than|no more than|at most|up ?to"
    r"|max(?:imum)?(?: of)?|budget(?: is| of)?)\s*:?\s*(?:₹|rs\.?|inr)?\s*" + _AMOUNT,
    # "₹300", "Rs 300"
    r"(?:₹|\brs\b\.?|\binr\b)\s*" + _AMOUNT,
    # "300 rupees", "300/-"
    r"(\d+(?:,\d+)*)\s*(?:₹|rupees?\b|rs\b|inr\b|bucks\b|/-)",
)
_ETA = r"(\d+)\s*-?\s*(?:mins?|minutes?)\b"


def _lowest(patterns, text: str) -> int | None:
    numbers = [
        int(number.replace(",", ""))
        for pattern in patterns
        for number in re.findall(pattern, text)
    ]
    return min(numbers, default=None)


def read_constraints(text: str) -> Found:
    text = text.lower().replace("’", "'")  # phones type a curly apostrophe
    return Found(
        max_total=_lowest(_MONEY, text),
        max_eta=_lowest([_ETA], text),
        allergens=_allergens(text),
        diet=_diet(text),
    )


# --- Yes ---

_YES = {
    "yes", "yes please", "confirm", "confirmed", "haan", "ha",
    "place it", "place the order", "yes place it",
}


def is_yes(text: str) -> bool:
    """Only a whole message that is a plain yes; anything longer is not."""
    if "?" in text:  # "yes?" asks, it does not confirm
        return False
    words = re.sub(r"[^\w\s]", "", text.lower()).split()
    return " ".join(words) in _YES
