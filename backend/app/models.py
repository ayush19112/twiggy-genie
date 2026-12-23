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
