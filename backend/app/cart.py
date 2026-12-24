"""The stored cart: its items, and the restrictions the user stated for this request.

Every public commerce function starts with load_cart, which locks the user's row until the
caller's transaction ends. So one user's calls run one at a time, on fresh data.
"""

from collections.abc import Iterable
from dataclasses import dataclass, fields, replace

import psycopg

from app.auth import MAX_BUDGET
from app.eta import distance_km, eta_minutes
from app.models import Dish, Restaurant, User
from app.policy import ALLERGENS, DIETS, Restrictions, blocked_reason, tighten
from app.results import ActiveRestrictions, CartResult, Item, Refused, RestaurantInfo

MAX_QUANTITY = 50  # of one dish
MAX_ETA_LIMIT = 24 * 60  # minutes

# --- Reading dishes ---

# The columns are exactly the fields of the two dataclasses, so no description.
CATALOG_COLUMNS = ", ".join(
    [f"dishes.{field.name}" for field in fields(Dish)]
    # dishes.restaurant_id is already in the list above
    + [
        f"restaurants.{field.name} AS restaurant_{field.name}"
        for field in fields(Restaurant)
        if field.name != "id"
    ]
)
CATALOG_TABLES = "dishes JOIN restaurants ON restaurants.id = dishes.restaurant_id"


def dish_from(row: dict) -> Dish:
    values = {field.name: row[field.name] for field in fields(Dish)}
    return Dish(**{**values, "allergens": frozenset(row["allergens"])})


def restaurant_from(row: dict) -> Restaurant:
    names = [field.name for field in fields(Restaurant)]
    return Restaurant(**{name: row[f"restaurant_{name}"] for name in names})


# --- The cart ---


@dataclass(frozen=True)
class Line:
    dish: Dish
    quantity: int


@dataclass(frozen=True)
class Cart:
    user: User
    asked: Restrictions  # stated in this request, on top of the profile
    restaurant: Restaurant | None  # None: the cart is empty
    lines: list[Line]

    @property
    def profile(self) -> Restrictions:
        return Restrictions(self.user.diet, self.user.allergens, self.user.budget, None)

    @property
    def rules(self) -> Restrictions:
        return tighten(
            self.profile,
            diet=self.asked.diet,
            allergens=self.asked.allergens,
            max_total=self.asked.max_total,
            max_eta=self.asked.max_eta,
        )

    @property
    def total(self) -> int:
        return sum(line.dish.price * line.quantity for line in self.lines)

    def eta_for(self, restaurant: Restaurant, dishes: list[Dish]) -> int:
        km = distance_km(self.user.lat, self.user.lng, restaurant.lat, restaurant.lng)
        return eta_minutes([dish.prep_minutes for dish in dishes], km)


# "nonveg" allows everything, so this asks for nothing.
NOTHING_ASKED = Restrictions("nonveg", frozenset(), None, None)


def asked_from(row: dict) -> Restrictions:
    """From a carts or a confirmations row: both have these columns."""
    return Restrictions(
        row["diet"] or "nonveg", row["allergens"], row["max_total"], row["max_eta_minutes"]
    )


def load_cart(conn: psycopg.Connection, user: User) -> Cart:
    # Lock first, then read: each statement sees what was committed before it began.
    # NO KEY, so inserting a row that refers to this user (a chat message) is not held up.
    row = conn.execute(
        """SELECT id, city, address, lat, lng, diet, allergens, budget
           FROM users WHERE id = %s FOR NO KEY UPDATE""",
        [user.id],
    ).fetchone()
    user = User(**{**row, "allergens": frozenset(row["allergens"])})
    stored = conn.execute("SELECT * FROM carts WHERE user_id = %s", [user.id]).fetchone()
    rows = conn.execute(
        f"""SELECT {CATALOG_COLUMNS}, cart_items.quantity
            FROM {CATALOG_TABLES} JOIN cart_items ON cart_items.dish_id = dishes.id
            WHERE cart_items.user_id = %s ORDER BY dishes.id""",
        [user.id],
    ).fetchall()
    return Cart(
        user=user,
        asked=asked_from(stored) if stored else NOTHING_ASKED,
        restaurant=restaurant_from(rows[0]) if rows else None,
        lines=[Line(dish_from(row), row["quantity"]) for row in rows],
    )


def restrict(
    conn: psycopg.Connection,
    cart: Cart,
    *,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    max_total: int | None = None,
    max_eta_minutes: int | None = None,
) -> Cart:
    """Save what the user just asked for, so it also applies to every later call."""
    if max_total is not None and not 1 <= max_total <= MAX_BUDGET:
        raise _bad_restriction(f"max_total must be from 1 to {MAX_BUDGET}")
    if max_eta_minutes is not None and not 1 <= max_eta_minutes <= MAX_ETA_LIMIT:
        raise _bad_restriction(f"max_eta_minutes must be from 1 to {MAX_ETA_LIMIT}")
    try:
        new = Restrictions(
            diet or "nonveg", frozenset(exclude_allergens or ()), max_total, max_eta_minutes
        )
    except ValueError:
        raise _bad_restriction(
            f"unknown diet or allergen; diets: {', '.join(DIETS)}; "
            f"allergens: {', '.join(sorted(ALLERGENS))}"
        ) from None

    asked = tighten(
        cart.asked,
        diet=new.diet,
        allergens=new.allergens,
        max_total=new.max_total,
        max_eta=new.max_eta,
    )
    if asked == cart.asked:
        return cart
    void_confirmation(conn, cart.user)
    conn.execute(
        """INSERT INTO carts (user_id, diet, allergens, max_total, max_eta_minutes)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (user_id) DO UPDATE SET
               diet = EXCLUDED.diet, allergens = EXCLUDED.allergens,
               max_total = EXCLUDED.max_total, max_eta_minutes = EXCLUDED.max_eta_minutes""",
        [cart.user.id, asked.diet, sorted(asked.allergens), asked.max_total, asked.max_eta],
    )
    return replace(cart, asked=asked)


def _bad_restriction(problem: str) -> Refused:
    # Said every time, so a client does not fix one value and drop the good ones sent with it.
    return Refused(
        "invalid_input", f"{problem}. nothing was saved; send all restrictions again"
    )


def void_confirmation(conn: psycopg.Connection, user: User) -> None:
    """The live one, if there is one. An expired one counts as live until it is voided."""
    conn.execute(
        """UPDATE confirmations SET voided_at = now()
           WHERE user_id = %s AND used_at IS NULL AND voided_at IS NULL""",
        [user.id],
    )


def empty_cart(conn: psycopg.Connection, cart: Cart) -> Cart:
    """After an order: remove the items and forget the restrictions stated for them.

    Only place_order calls this. Removing the last dish must not forget "no peanuts",
    because the user may be about to add another dish instead.
    """
    conn.execute("DELETE FROM cart_items WHERE user_id = %s", [cart.user.id])
    conn.execute("DELETE FROM carts WHERE user_id = %s", [cart.user.id])
    return Cart(cart.user, NOTHING_ASKED, None, [])


def is_id(text: str) -> bool:
    """False for text no id can be, such as a NUL, which the database raises an error for."""
    return text.isascii() and text.isprintable()


def check_dish(cart: Cart, restaurant: Restaurant, dish: Dish) -> None:
    """The rules for one dish. Used at add, and for every dish at preview and place."""
    if restaurant.city != cart.user.city:
        raise Refused("wrong_city", f"{restaurant.name} does not deliver to {cart.user.city}")
    if not restaurant.is_open:
        raise Refused("restaurant_closed", f"{restaurant.name} is closed")
    reason = blocked_reason(dish, cart.rules)
    if reason:
        raise Refused("dish_blocked", f"{dish.name}: {reason}")


# --- Public functions ---


def add_to_cart(
    conn: psycopg.Connection,
    user: User,
    dish_id: str,
    quantity: int = 1,
    mode: str = "add",
    replace_cart: bool = False,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
    max_total: int | None = None,
    max_eta_minutes: int | None = None,
) -> CartResult:
    """mode "add" adds to what is there; "set" sets the quantity, and 0 removes the dish."""
    cart = load_cart(conn, user)
    try:
        cart = restrict(
            conn,
            cart,
            diet=diet,
            exclude_allergens=exclude_allergens,
            max_total=max_total,
            max_eta_minutes=max_eta_minutes,
        )
        cart = _change(conn, cart, dish_id, quantity, mode, replace_cart)
    except Refused as refusal:
        return CartResult(status=refusal.status, message=refusal.message, **cart_fields(cart))
    return CartResult(**cart_fields(cart))


def _change(
    conn: psycopg.Connection, cart: Cart, dish_id: str, quantity: int, mode: str, replace_cart: bool
) -> Cart:
    if mode not in ("add", "set"):
        raise Refused("invalid_input", 'mode must be "add" or "set"')
    if quantity < (1 if mode == "add" else 0):
        raise Refused("invalid_input", "quantity must be at least 1, or 0 with mode set to remove")
    others = [line for line in cart.lines if line.dish.id != dish_id]
    current = sum(line.quantity for line in cart.lines if line.dish.id == dish_id)

    if quantity == 0:  # no other rule may stop a user from removing a dish
        if not current:
            raise Refused("not_found", "that dish is not in the cart")
        void_confirmation(conn, cart.user)
        conn.execute(
            "DELETE FROM cart_items WHERE user_id = %s AND dish_id = %s", [cart.user.id, dish_id]
        )
        return replace(cart, restaurant=cart.restaurant if others else None, lines=others)

    if mode == "add":
        quantity += current
    if quantity > MAX_QUANTITY:
        raise Refused("invalid_input", f"at most {MAX_QUANTITY} of one dish")
    row = is_id(dish_id) and conn.execute(
        f"SELECT {CATALOG_COLUMNS} FROM {CATALOG_TABLES} WHERE dishes.id = %s", [dish_id]
    ).fetchone()
    if not row:
        raise Refused("not_found", "no dish has that id")
    dish, restaurant = dish_from(row), restaurant_from(row)
    check_dish(cart, restaurant, dish)

    switching = cart.restaurant is not None and cart.restaurant.id != restaurant.id
    if switching and not replace_cart:
        raise Refused(
            "other_restaurant",
            f"the cart has dishes from {cart.restaurant.name}, and an order can have only one "
            "restaurant; if the user agrees to drop them, call again with replace_cart=true",
        )
    void_confirmation(conn, cart.user)
    if switching:  # the restrictions stay: the user is still allergic
        conn.execute("DELETE FROM cart_items WHERE user_id = %s", [cart.user.id])
        others = []
    conn.execute(
        """INSERT INTO cart_items (user_id, dish_id, quantity) VALUES (%s, %s, %s)
           ON CONFLICT (user_id, dish_id) DO UPDATE SET quantity = EXCLUDED.quantity""",
        [cart.user.id, dish_id, quantity],
    )
    lines = sorted([*others, Line(dish, quantity)], key=lambda line: line.dish.id)
    return replace(cart, restaurant=restaurant, lines=lines)


def view_cart(conn: psycopg.Connection, user: User) -> CartResult:
    return CartResult(**cart_fields(load_cart(conn, user)))


def remember(
    conn: psycopg.Connection,
    user: User,
    *,
    diet: str | None,
    allergens: Iterable[str],
    max_total: int | None,
    max_eta: int | None,
) -> tuple[CartResult, Restrictions]:
    """Save what code read from the user's own words, before any model sees them.

    Returns the cart, and all that the user has asked for on top of the profile. A number out
    of range is moved into it, because refusing it would lose an allergy said with it.
    """
    cart = restrict(
        conn,
        load_cart(conn, user),
        diet=diet,
        exclude_allergens=list(allergens),
        max_total=None if max_total is None else min(max(max_total, 1), MAX_BUDGET),
        max_eta_minutes=None if max_eta is None else min(max(max_eta, 1), MAX_ETA_LIMIT),
    )
    return CartResult(**cart_fields(cart)), cart.asked


def clear_restrictions(conn: psycopg.Connection, user: User) -> CartResult:
    """Forget what the user asked for on top of their profile. The items stay.

    For the user's own click only, so it is not an MCP tool: a model must not loosen a rule.
    """
    cart = load_cart(conn, user)
    void_confirmation(conn, cart.user)
    conn.execute("DELETE FROM carts WHERE user_id = %s", [cart.user.id])
    return CartResult(**cart_fields(replace(cart, asked=NOTHING_ASKED)))


# --- Output ---


def active(cart: Cart) -> ActiveRestrictions:
    rules = cart.rules
    return ActiveRestrictions(
        diet=rules.diet,
        allergens=sorted(rules.allergens),
        max_total=rules.max_total,
        max_eta_minutes=rules.max_eta,
    )


def cart_fields(cart: Cart) -> dict:
    """The fields that a CartResult and a PreviewResult share."""
    dishes = [line.dish for line in cart.lines]
    return {
        "active_restrictions": active(cart),
        "restaurant": restaurant_info(cart.restaurant) if cart.restaurant else None,
        "items": [
            Item(
                dish_id=line.dish.id,
                name=line.dish.name,
                price=line.dish.price,
                quantity=line.quantity,
            )
            for line in cart.lines
        ],
        "total": cart.total,
        "eta_minutes": cart.eta_for(cart.restaurant, dishes) if dishes else None,
    }


def restaurant_info(restaurant: Restaurant) -> RestaurantInfo:
    return RestaurantInfo.model_validate(restaurant, from_attributes=True)
