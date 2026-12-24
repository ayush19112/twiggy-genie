"""Preview, place, track and cancel.

An order needs a confirmation id, and only a preview that passed every rule makes one.
"""

import hashlib
import json
import os
import secrets
from collections import defaultdict
from dataclasses import replace

import psycopg

from app.cart import (
    Cart,
    active,
    asked_from,
    cart_fields,
    check_dish,
    empty_cart,
    is_id,
    load_cart,
    restrict,
    void_confirmation,
)
from app.lifecycle import can_cancel, status_at
from app.models import User
from app.policy import HIGH_VALUE, is_high_value, over_budget, too_slow
from app.results import Item, Order, OrderResult, PreviewResult, Refused

CONFIRMATION_SECONDS = 600


def _cart_hash(cart: Cart) -> str:
    """Changes if a dish, a quantity, a price or the address does."""
    lines = sorted([line.dish.id, line.quantity, line.dish.price] for line in cart.lines)
    return hashlib.sha256(json.dumps([cart.user.address, lines]).encode()).hexdigest()


def _check_cart(cart: Cart) -> None:
    """Every rule except the two that a user can overrule: budget and high value."""
    if not cart.lines:
        raise Refused("empty_cart", "the cart is empty")
    for line in cart.lines:
        check_dish(cart, cart.restaurant, line.dish)
    eta = cart.eta_for(cart.restaurant, [line.dish for line in cart.lines])
    if too_slow(eta, cart.rules):
        raise Refused(
            "too_slow", f"delivery takes {eta} minutes; the limit is {cart.rules.max_eta}"
        )


# --- Preview ---


def preview_order(
    conn: psycopg.Connection,
    user: User,
    max_total: int | None = None,
    max_eta_minutes: int | None = None,
    allow_over_budget: bool = False,
    acknowledge_high_value: bool = False,
    exclude_allergens: list[str] | None = None,
    diet: str | None = None,
) -> PreviewResult:
    """Check every rule and, if all pass, return a confirmation id for exactly this cart."""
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
        void_confirmation(conn, cart.user)
        _check_cart(cart)
        _check_extra_yeses(conn, cart, allow_over_budget, acknowledge_high_value)
        confirmation = _create_confirmation(conn, cart)
    except Refused as refusal:
        return PreviewResult(
            status=refusal.status,
            message=refusal.message,
            address=cart.user.address,
            **cart_fields(cart),
        )

    warnings = []
    # Said even if a higher limit for this order allows it.
    if over_budget(cart.total, cart.profile):
        warnings.append(f"₹{cart.total} is above the profile budget of ₹{cart.user.budget}")
    if over_budget(cart.total, cart.asked):
        warnings.append(f"₹{cart.total} is above this order's limit of ₹{cart.asked.max_total}")
    if is_high_value(cart.total):
        warnings.append(f"₹{cart.total} is a high value order (above ₹{HIGH_VALUE})")
    return PreviewResult(
        address=cart.user.address,
        confirmation_id=confirmation["id"],
        expires_at=confirmation["expires_at"],
        warnings=warnings,
        **cart_fields(cart),
    )


def _check_extra_yeses(
    conn: psycopg.Connection, cart: Cart, allow_over_budget: bool, acknowledge_high_value: bool
) -> None:
    """Each flag counts only if this same cart was refused for that reason before."""
    refused = conn.execute(
        "SELECT over_budget_hash, high_value_hash FROM carts WHERE user_id = %s", [cart.user.id]
    ).fetchone() or {"over_budget_hash": None, "high_value_hash": None}
    cart_hash = _cart_hash(cart)

    # The cap is part of it: a yes to going over 300 is not a yes to going over 200.
    budget_hash = f"{cart_hash}:{cart.rules.max_total}"
    if over_budget(cart.total, cart.rules) and not (
        allow_over_budget and refused["over_budget_hash"] == budget_hash
    ):
        conn.execute(
            """INSERT INTO carts (user_id, over_budget_hash) VALUES (%s, %s)
               ON CONFLICT (user_id) DO UPDATE SET over_budget_hash = EXCLUDED.over_budget_hash""",
            [cart.user.id, budget_hash],
        )
        raise Refused(
            "over_budget",
            f"the total is ₹{cart.total} and the budget is ₹{cart.rules.max_total}; only if the "
            "user agrees to go over it, call again with allow_over_budget=true",
        )

    if is_high_value(cart.total) and not (
        acknowledge_high_value and refused["high_value_hash"] == cart_hash
    ):
        conn.execute(
            """INSERT INTO carts (user_id, high_value_hash) VALUES (%s, %s)
               ON CONFLICT (user_id) DO UPDATE SET high_value_hash = EXCLUDED.high_value_hash""",
            [cart.user.id, cart_hash],
        )
        raise Refused(
            "needs_high_value_confirmation",
            f"the total is ₹{cart.total}, above ₹{HIGH_VALUE}; only if the user says yes to that "
            "amount, call again with acknowledge_high_value=true (and any flag sent this time)",
        )


def _create_confirmation(conn: psycopg.Connection, cart: Cart) -> dict:
    # The cart passed _check_extra_yeses, so if it is over a limit the user agreed to that.
    # clock_timestamp() is the real time; now() is when the transaction began.
    return conn.execute(
        """INSERT INTO confirmations (id, user_id, cart_hash, total, diet, allergens, max_total,
               max_eta_minutes, allow_over_budget, acknowledge_high_value, expires_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
               clock_timestamp() + make_interval(secs => %s))
           RETURNING id, expires_at""",
        [
            secrets.token_urlsafe(16),
            cart.user.id,
            _cart_hash(cart),
            cart.total,
            cart.asked.diet,
            sorted(cart.asked.allergens),
            cart.asked.max_total,
            cart.asked.max_eta,
            over_budget(cart.total, cart.rules),
            is_high_value(cart.total),
            CONFIRMATION_SECONDS,
        ],
    ).fetchone()


# --- Place ---


def place_order(conn: psycopg.Connection, user: User, confirmation_id: str) -> OrderResult:
    """All in the caller's one transaction. load_cart locks the user, so a second call at the
    same time waits here, and then finds the confirmation used."""
    cart = load_cart(conn, user)
    try:
        confirmation = _valid_confirmation(conn, cart, confirmation_id)
        cart = replace(cart, asked=asked_from(confirmation))
        _check_cart(cart)
        if over_budget(cart.total, cart.rules) and not confirmation["allow_over_budget"]:
            raise Refused("over_budget", "the total is now over the budget; preview again")
        if is_high_value(cart.total) and not confirmation["acknowledge_high_value"]:
            raise Refused(
                "needs_high_value_confirmation",
                f"the total is now above ₹{HIGH_VALUE}; preview again",
            )
    except Refused as refusal:
        return OrderResult(
            status=refusal.status, message=refusal.message, active_restrictions=active(cart)
        )

    order_id = conn.execute(
        """INSERT INTO orders (user_id, confirmation_id, restaurant_id, address, total,
               eta_minutes, placed_at)
           VALUES (%s, %s, %s, %s, %s, %s, clock_timestamp()) RETURNING id""",
        [
            cart.user.id,
            confirmation_id,
            cart.restaurant.id,
            cart.user.address,
            cart.total,
            cart.eta_for(cart.restaurant, [line.dish for line in cart.lines]),
        ],
    ).fetchone()["id"]
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO order_items (order_id, user_id, dish_id, name, price, quantity)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [
                [order_id, cart.user.id, dish.id, dish.name, dish.price, quantity]
                for dish, quantity in ((line.dish, line.quantity) for line in cart.lines)
            ],
        )
    conn.execute(
        "UPDATE confirmations SET used_at = now() WHERE id = %s AND user_id = %s",
        [confirmation_id, cart.user.id],
    )
    cart = empty_cart(conn, cart)
    order = _read_order(conn, cart.user, order_id)
    return OrderResult(active_restrictions=active(cart), order=order)


def _valid_confirmation(conn: psycopg.Connection, cart: Cart, confirmation_id: str) -> dict:
    row = is_id(confirmation_id) and conn.execute(
        """SELECT *, expires_at <= clock_timestamp() AS expired
           FROM confirmations WHERE id = %s AND user_id = %s""",
        [confirmation_id, cart.user.id],
    ).fetchone()
    if not row:
        raise Refused("confirmation_not_found", "no such confirmation id; call preview_order")
    if row["used_at"]:
        raise Refused("confirmation_used", "this confirmation was already used to place an order")
    if row["voided_at"] or row["cart_hash"] != _cart_hash(cart):
        raise Refused("confirmation_stale", "the cart changed after this preview; preview again")
    if row["expired"]:
        raise Refused("confirmation_expired", "this confirmation has expired; preview again")
    return row


# --- Track and cancel ---


def track_order(conn: psycopg.Connection, user: User, order_id: int | None = None) -> OrderResult:
    """This order, or the latest one."""
    cart = load_cart(conn, user)
    order = _read_order(conn, user, order_id)
    if order is None:
        return _no_order(cart)
    return OrderResult(active_restrictions=active(cart), order=order)


def list_orders(conn: psycopg.Connection, user: User) -> list[Order]:
    """The latest 20, newest first."""
    return _read_orders(conn, user, None, limit=20)


def cancel_order(conn: psycopg.Connection, user: User, order_id: int) -> OrderResult:
    cart = load_cart(conn, user)
    if order_id is None:  # _read_order would take that to mean the latest
        return OrderResult(
            status="invalid_input",
            message="order_id is required",
            active_restrictions=active(cart),
        )
    order = _read_order(conn, user, order_id)
    if order is None:
        return _no_order(cart)
    if not order.can_cancel:
        return OrderResult(
            status="cannot_cancel",
            message=f"the order is {order.order_status}; it can be cancelled only while "
            "PLACED or ACCEPTED",
            active_restrictions=active(cart),
            order=order,
        )
    conn.execute(
        "UPDATE orders SET cancelled_at = clock_timestamp() WHERE id = %s AND user_id = %s",
        [order.order_id, user.id],
    )
    return OrderResult(active_restrictions=active(cart), order=_read_order(conn, user, order_id))


def _no_order(cart: Cart) -> OrderResult:
    # The same answer whether it does not exist or is someone else's.
    return OrderResult(
        status="not_found", message="no such order", active_restrictions=active(cart)
    )


def _stage_seconds() -> tuple[int, ...]:
    seconds = os.environ.get("ORDER_STAGE_SECONDS") or "120,60,120,180"
    return tuple(int(part) for part in seconds.split(","))


def _read_order(conn: psycopg.Connection, user: User, order_id: int | None) -> Order | None:
    """This order, or the latest one if order_id is None."""
    orders = _read_orders(conn, user, order_id, limit=1)
    return orders[0] if orders else None


def _read_orders(
    conn: psycopg.Connection, user: User, order_id: int | None, limit: int
) -> list[Order]:
    # numeric, because an id too big for a bigint should be not found, not an error.
    rows = conn.execute(
        """SELECT orders.*, restaurants.name AS restaurant_name, clock_timestamp() AS now
           FROM orders JOIN restaurants ON restaurants.id = orders.restaurant_id
           WHERE orders.user_id = %(user_id)s
             AND (%(order_id)s::numeric IS NULL OR orders.id = %(order_id)s::numeric)
           ORDER BY orders.id DESC LIMIT %(limit)s""",
        {"user_id": user.id, "order_id": order_id, "limit": limit},
    ).fetchall()
    items = defaultdict(list)
    for item in conn.execute(
        """SELECT order_id, dish_id, name, price, quantity FROM order_items
           WHERE order_id = ANY(%s) AND user_id = %s ORDER BY dish_id""",
        [[row["id"] for row in rows], user.id],
    ):
        items[item["order_id"]].append(Item(**item))
    return [_order_from(row, items[row["id"]]) for row in rows]


def _order_from(row: dict, items: list[Item]) -> Order:
    status = status_at(row["placed_at"], row["now"], row["cancelled_at"], _stage_seconds())
    return Order(
        order_id=row["id"],
        order_status=status,
        can_cancel=can_cancel(status),
        restaurant_name=row["restaurant_name"],
        address=row["address"],
        items=items,
        total=row["total"],
        eta_minutes=row["eta_minutes"],
        placed_at=row["placed_at"],
    )
