"""What the commerce functions return.

A refusal is a normal result with a status other than "ok" and a message to tell the user.
It is not an exception, because the caller must still commit: a refusal can save something,
such as a new restriction, or the fact that the user was told "over budget".
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Status = Literal[
    "ok",
    "invalid_input",
    "not_found",
    "wrong_city",
    "restaurant_closed",
    "dish_blocked",
    "other_restaurant",
    "empty_cart",
    "too_slow",
    "over_budget",
    "needs_high_value_confirmation",
    "confirmation_not_found",
    "confirmation_used",
    "confirmation_stale",
    "confirmation_expired",
    "cannot_cancel",
]


class Refused(Exception):
    """Raised inside the commerce functions; each public one turns it into a result."""

    def __init__(self, status: Status, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class ActiveRestrictions(BaseModel):
    """The profile and this request together: what the next call will be checked against."""

    diet: str
    allergens: list[str]
    max_total: int | None
    max_eta_minutes: int | None


class Result(BaseModel):
    status: Status = "ok"
    message: str = ""
    active_restrictions: ActiveRestrictions


class RestaurantInfo(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    open_hours: str
    is_open: bool


class DishInfo(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    rating: float
    eta_minutes: int  # if ordered alone


class RestaurantHit(RestaurantInfo):
    dishes: list[DishInfo]
    more_dishes: int  # further matches that are not listed


class SearchResult(Result):
    restaurants: list[RestaurantHit] = []
    more_restaurants: int = 0
    excluded: dict[str, int] = {}  # reason: how many matching dishes it ruled out


class MenuDish(DishInfo):
    allowed: bool
    blocked_reason: str | None


class MenuResult(Result):
    restaurant: RestaurantInfo | None = None
    dishes: list[MenuDish] = []


class Item(BaseModel):
    dish_id: str
    name: str
    price: int  # for one
    quantity: int


class CartResult(Result):
    """After a refusal this is still the cart as it now stands."""

    restaurant: RestaurantInfo | None = None
    items: list[Item] = []
    total: int = 0
    eta_minutes: int | None = None  # None: the cart is empty


class PreviewResult(CartResult):
    address: str
    confirmation_id: str | None = None  # only when status is "ok"
    expires_at: datetime | None = None
    warnings: list[str] = []


class Order(BaseModel):
    order_id: int
    order_status: str
    can_cancel: bool
    restaurant_name: str
    address: str
    items: list[Item]
    total: int
    eta_minutes: int
    placed_at: datetime


class OrderResult(Result):
    order: Order | None = None
