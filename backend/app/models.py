from dataclasses import dataclass


@dataclass(frozen=True)
class Dish:
    id: str
    restaurant_id: str
    name: str
    veg_type: str  # veg, egg or nonveg
    jain_friendly: bool
    spice_level: int
    allergens: frozenset[str]
    price: int  # rupees
    prep_minutes: int
    rating: float


@dataclass(frozen=True)
class Restaurant:
    """Has no description: that text may hold prompt injections, so it is never loaded."""

    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str  # shown, not enforced
    is_open: bool


@dataclass(frozen=True)
class User:
    id: int
    city: str
    address: str
    lat: float
    lng: float
    diet: str
    allergens: frozenset[str]
    budget: int | None  # rupees; None means no cap
