"""The things a user can do. REST, MCP and Genie call these and nothing below them.

list_orders and clear_restrictions are for REST, remember is for Genie: they are not MCP tools.

Each takes (conn, user, ...) and returns a model from app.results. None of them commits: use
`with connect() as conn:`, and commit after a refusal too (see app.results).
"""

from app.cart import add_to_cart, clear_restrictions, remember, view_cart
from app.orders import cancel_order, list_orders, place_order, preview_order, track_order
from app.search import menu, search

__all__ = [
    "search",
    "menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
    "list_orders",
    "clear_restrictions",
    "remember",
]
