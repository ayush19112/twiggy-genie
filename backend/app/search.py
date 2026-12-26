"""Finding dishes: search and menu."""

from collections import Counter, defaultdict

import psycopg

from app import meals
from app.cart import (
    CATALOG_COLUMNS,
    CATALOG_TABLES,
    Cart,
    active,
    dish_from,
    is_id,
    load_cart,
    restaurant_from,
    restaurant_info,
    restrict,
)
from app.models import Dish, Restaurant, User
from app.policy import blocked_reason, too_slow
from app.results import DishInfo, MenuDish, MenuResult, Refused, RestaurantHit, SearchResult

MAX_RESTAURANTS = 5
MAX_DISHES = 5  # for each restaurant


def search(
    conn: psycopg.Connection,
    user: User,
    cuisine: str | None = None,
    query: str | None = None,
    veg_only: bool = False,
    min_rating: float | None = None,
    max_price: int | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
) -> SearchResult:
    """Dishes in the user's city that they may order now, best rated restaurants first.

    The time limit, allergens and diet are saved and apply to later calls. The other
    filters are for this search only. min_rating is the restaurant's, max_price a dish's.
    """
    cart = load_cart(conn, user)
    try:
        cart = restrict(
            conn,
            cart,
            diet=diet,
            exclude_allergens=exclude_allergens,
            max_eta_minutes=max_eta_minutes,
        )
    except Refused as refusal:
        return SearchResult(
            status=refusal.status, message=refusal.message, active_restrictions=active(cart)
        )

    # One city is about 500 dishes, so they are filtered here, by the same Python rules as
    # everywhere else, and not by a second copy of the rules in SQL.
    rows = conn.execute(
        f"SELECT {CATALOG_COLUMNS} FROM {CATALOG_TABLES} WHERE restaurants.city = %s",
        [cart.user.city],
    ).fetchall()
    in_city = [(restaurant_from(row), dish_from(row)) for row in rows]
    # Before any other filter, so a blocked prawn curry is reported as excluded, and not
    # replaced by whatever a restaurant with "prawn" in its name sells.
    named = _matching(query, in_city) if query else in_city

    found: dict[Restaurant, list[Dish]] = defaultdict(list)
    excluded = Counter()
    for restaurant, dish in named:
        wanted = (
            (not cuisine or cuisine.strip().lower() in restaurant.cuisine.lower())
            and (not veg_only or dish.veg_type == "veg")
            and (min_rating is None or restaurant.rating >= min_rating)
            and (max_price is None or dish.price <= max_price)
            and (min_spice is None or dish.spice_level >= min_spice)
        )
        if not wanted:
            continue
        reason = _why_not(cart, restaurant, dish)
        if reason:
            excluded[reason] += 1
        else:
            found[restaurant].append(dish)

    # The id settles ties, so the same search always gives the same answer.
    best = sorted(found, key=lambda restaurant: (-restaurant.rating, restaurant.id))
    message = "" if found else empty_message(cart.user.city, excluded)
    if not named and (words := meals.filter_words(query or "")):
        message += (
            f"; leave {', '.join(words)} out of query and use diet, min_spice or "
            "exclude_allergens for that"
        )
    return SearchResult(
        message=message,
        active_restrictions=active(cart),
        restaurants=[_hit(cart, r, found[r]) for r in best[:MAX_RESTAURANTS]],
        more_restaurants=max(0, len(best) - MAX_RESTAURANTS),
        excluded=dict(excluded),
    )


def empty_message(city: str, excluded: Counter) -> str:
    """Why a search found nothing. The reasons are in the text so that a model reads them."""
    message = f"nothing in {city} matches and may be ordered"
    if excluded:
        reasons = "; ".join(f"{n} dishes: {reason}" for reason, n in excluded.most_common())
        message += f" ({reasons})"
    return message


def _matching(
    query: str, dishes: list[tuple[Restaurant, Dish]]
) -> list[tuple[Restaurant, Dish]]:
    """The dishes with that name. Only if the city has none: by restaurant name or cuisine."""
    by_name = [(r, dish) for r, dish in dishes if meals.matches_name(query, dish.name)]
    return by_name or [
        (r, dish) for r, dish in dishes if meals.matches(query, dish.name, r.name, r.cuisine)
    ]


def _wrong_city(cart: Cart, restaurant: Restaurant) -> str | None:
    if restaurant.city == cart.user.city:
        return None
    return f"{restaurant.name} does not deliver to {cart.user.city}"


def _why_not(cart: Cart, restaurant: Restaurant, dish: Dish) -> str | None:
    """Why this dish, ordered alone, would be refused, or None."""
    if wrong_city := _wrong_city(cart, restaurant):
        return wrong_city
    if not restaurant.is_open:
        return "restaurant is closed"
    if too_slow(cart.eta_for(restaurant, [dish]), cart.rules):
        return f"takes longer than {cart.rules.max_eta} minutes"
    return blocked_reason(dish, cart.rules)


def _hit(cart: Cart, restaurant: Restaurant, dishes: list[Dish]) -> RestaurantHit:
    dishes = sorted(dishes, key=lambda dish: (-dish.rating, dish.id))
    return RestaurantHit(
        **restaurant_info(restaurant).model_dump(),
        dishes=[DishInfo(**_dish_fields(cart, restaurant, dish)) for dish in dishes[:MAX_DISHES]],
        more_dishes=max(0, len(dishes) - MAX_DISHES),
    )


def _dish_fields(cart: Cart, restaurant: Restaurant, dish: Dish) -> dict:
    return {
        "id": dish.id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": sorted(dish.allergens),
        "price": dish.price,
        "rating": dish.rating,
        "eta_minutes": cart.eta_for(restaurant, [dish]),
    }


def menu(
    conn: psycopg.Connection,
    user: User,
    restaurant_id: str,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
) -> MenuResult:
    """Every dish of one restaurant, each marked allowed or blocked for this user."""
    cart = load_cart(conn, user)
    try:
        cart = restrict(conn, cart, diet=diet, exclude_allergens=exclude_allergens)
        rows = is_id(restaurant_id) and conn.execute(
            f"""SELECT {CATALOG_COLUMNS} FROM {CATALOG_TABLES}
                WHERE restaurants.id = %s ORDER BY dishes.id""",
            [restaurant_id],
        ).fetchall()
        if not rows:
            raise Refused("not_found", "no restaurant has that id")
    except Refused as refusal:
        return MenuResult(
            status=refusal.status, message=refusal.message, active_restrictions=active(cart)
        )

    restaurant = restaurant_from(rows[0])
    dishes = []
    for dish in map(dish_from, rows):
        reason = _why_not(cart, restaurant, dish)
        fields = _dish_fields(cart, restaurant, dish)
        dishes.append(MenuDish(**fields, allowed=reason is None, blocked_reason=reason))
    message = _wrong_city(cart, restaurant) or ""
    if not message and not restaurant.is_open:
        message = f"{restaurant.name} is closed: it takes no orders"
    return MenuResult(
        message=message,
        active_restrictions=active(cart),
        restaurant=restaurant_info(restaurant),
        dishes=dishes,
    )
