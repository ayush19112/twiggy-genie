from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from app.models import Dish

# Strictest first.
DIETS = ("jain", "veg", "eggetarian", "nonveg")
ALLERGENS = frozenset({"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"})
# The same values as types, so REST and MCP clients see the allowed ones in the schema.
Diet = Literal[*DIETS]
Allergen = Literal[*sorted(ALLERGENS)]

HIGH_VALUE = 2000  # rupees; an order above this needs an extra yes


@dataclass(frozen=True)
class Restrictions:
    diet: str
    allergens: frozenset[str]
    max_total: int | None
    max_eta: int | None

    def __post_init__(self):
        # Copy, so a set the caller still holds cannot change these rules later.
        # object.__setattr__ is how a frozen dataclass sets its own field.
        object.__setattr__(self, "allergens", frozenset(self.allergens))
        if self.diet not in DIETS:
            raise ValueError(f"unknown diet: {self.diet}")
        unknown = self.allergens - ALLERGENS
        if unknown:
            raise ValueError(f"unknown allergens: {', '.join(sorted(unknown))}")


def _diet_allows(diet: str, dish: Dish) -> bool:
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    return True


def blocked_reason(dish: Dish, r: Restrictions) -> str | None:
    """Why this dish may not be ordered, or None if it may."""
    if not _diet_allows(r.diet, dish):
        return f"not allowed on a {r.diet} diet"
    found = dish.allergens & r.allergens
    if found:
        return f"contains {', '.join(sorted(found))}"
    return None


def tighten(
    r: Restrictions,
    *,
    diet: str | None = None,
    allergens: Iterable[str] = (),
    max_total: int | None = None,
    max_eta: int | None = None,
) -> Restrictions:
    """Add request restrictions. Diet and allergens only get stricter; a given cap replaces the old one."""
    new_diet = r.diet
    if diet is not None:
        # min by position in DIETS keeps the stricter one; an unknown diet raises ValueError.
        new_diet = min(r.diet, diet, key=DIETS.index)
    return Restrictions(
        diet=new_diet,
        allergens=r.allergens | frozenset(allergens),
        max_total=r.max_total if max_total is None else max_total,
        max_eta=r.max_eta if max_eta is None else max_eta,
    )


def over_budget(total: int, r: Restrictions) -> bool:
    return r.max_total is not None and total > r.max_total


def too_slow(eta: int, r: Restrictions) -> bool:
    return r.max_eta is not None and eta > r.max_eta


def is_high_value(total: int) -> bool:
    return total > HIGH_VALUE
