"""The MCP server at /mcp: eight tools, each a thin wrapper over one commerce function."""

import os
from collections.abc import Callable
from typing import Annotated, Literal

import anyio.to_thread
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.utilities.func_metadata import ArgModelBase
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import AfterValidator, Field

from app import auth, commerce
from app.auth import MAX_BUDGET
from app.cart import MAX_ETA_LIMIT, MAX_QUANTITY
from app.db import connect
from app.policy import Allergen, Diet
from app.results import CartResult, MenuResult, OrderResult, PreviewResult, SearchResult

# --- Who is calling ---


class DatabaseTokenVerifier:
    """The SDK calls this for every request. None makes it answer 401."""

    async def verify_token(self, token: str) -> AccessToken | None:
        # In a thread, so a slow database does not hold up other requests.
        user_id = await anyio.to_thread.run_sync(self._user_id, token)
        if user_id is None:
            return None
        return AccessToken(token=token, client_id=user_id, subject=user_id, scopes=[])

    @staticmethod
    def _user_id(token: str) -> str | None:
        with connect() as conn:
            user = auth.user_for_token(conn, token)
        return str(user.id) if user else None


def as_user(function: Callable, **arguments):
    """Run a commerce function as the caller, in one transaction.

    A refusal is a normal return value, so what it saved is committed too.
    """
    with connect() as conn:
        user = auth.user_for_token(conn, get_access_token().token)
        if user is None:  # logged out since the check above
            raise ToolError("this token is no longer valid")
        return function(conn, user, **arguments)


# --- The server ---

# By default the SDK drops arguments a tool does not have. Here that would lose a misspelt
# "allergens" in silence, so they are an error instead. Must run before the tools are defined.
ArgModelBase.model_config["extra"] = "forbid"

INSTRUCTIONS = """\
Order food in the user's city. Usual order of calls: search_restaurants (or get_menu),
add_to_cart, preview_order, show the preview to the user and get a yes, place_order.
Pass every allergy as exclude_allergens and every diet as diet. They apply on top of the user's
profile and stay active until an order is placed; active_restrictions shows them.
Every result has a status. If it is not "ok", that step was refused and message says why.
Prices are in rupees."""

mcp = MCPServer(
    "twiggy-genie",
    title="Twiggy Genie",
    version="0.1.0",
    instructions=INSTRUCTIONS,
    token_verifier=DatabaseTokenVerifier(),
    # We have no OAuth sign-in: a user pastes a token. The SDK still demands an issuer, but with
    # no resource_server_url it never sends it, so clients are not led into a sign-in.
    auth=AuthSettings(issuer_url="https://unused.invalid", resource_server_url=None),
)

READS = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
# Clients may use this hint to ask the user before the call.
COMMITS = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

# Some clients send null for an argument they leave out. bool(None) is False.
Flag = Annotated[bool | None, AfterValidator(bool)]
ExcludeAllergens = Annotated[
    list[Allergen] | None,
    Field(description="Allergens to avoid. Remembered. A nut allergy is peanut and tree_nut."),
]
DietLimit = Annotated[
    Diet | None,
    Field(description="Remembered. Can only make the profile's diet stricter."),
]
MaxTotal = Annotated[
    int | None,
    Field(ge=1, le=MAX_BUDGET, description="Cap in rupees for the whole order. Remembered."),
]
MaxEta = Annotated[
    int | None,
    Field(ge=1, le=MAX_ETA_LIMIT, description="Longest delivery time in minutes. Remembered."),
]


@mcp.tool(annotations=WRITES)
def search_restaurants(
    query: Annotated[
        str | None,
        Field(
            description="Dish, restaurant or cuisine name, or breakfast, lunch, dinner, dessert. "
            "One kind of name at a time, and short: every word must match. For a dish of one "
            "cuisine, put the cuisine in cuisine. Dish names win over the other two."
        ),
    ] = None,
    cuisine: Annotated[
        str | None,
        Field(
            description="North Indian, South Indian, Chinese, Street Food, Healthy, Seafood, "
            "Biryani or Desserts."
        ),
    ] = None,
    veg_only: Annotated[
        Flag, Field(description="For this search only. For a vegetarian user, set diet instead.")
    ] = False,
    min_rating: Annotated[
        float | None, Field(ge=0, le=5, description="Lowest restaurant rating.")
    ] = None,
    max_price: Annotated[
        int | None,
        Field(
            ge=0,
            description="Highest price of one dish. The cap for the whole order is "
            "max_total in add_to_cart or preview_order.",
        ),
    ] = None,
    min_spice: Annotated[
        int | None, Field(ge=0, le=5, description="0 is not spicy, 5 is the hottest.")
    ] = None,
    max_eta_minutes: MaxEta = None,
    exclude_allergens: ExcludeAllergens = None,
    diet: DietLimit = None,
) -> SearchResult:
    """Find dishes this user may order now, from open restaurants in their city, best rated first.

    Pass allergies as exclude_allergens and a diet as diet: both are remembered for later calls.
    veg_only is not remembered. Returns at most 5 restaurants with 5 dishes each; get_menu has all.
    """
    return as_user(
        commerce.search,
        query=query,
        cuisine=cuisine,
        veg_only=veg_only,
        min_rating=min_rating,
        max_price=max_price,
        min_spice=min_spice,
        max_eta_minutes=max_eta_minutes,
        exclude_allergens=exclude_allergens,
        diet=diet,
    )


@mcp.tool(annotations=WRITES)
def get_menu(
    restaurant_id: Annotated[str, Field(description="Such as R001.")],
    exclude_allergens: ExcludeAllergens = None,
    diet: DietLimit = None,
) -> MenuResult:
    """Every dish of one restaurant. allowed says if this user may order it, blocked_reason why not.

    Pass allergies as exclude_allergens and a diet as diet: both are remembered for later calls.
    """
    return as_user(
        commerce.menu, restaurant_id=restaurant_id, exclude_allergens=exclude_allergens, diet=diet
    )


@mcp.tool(annotations=WRITES)
def add_to_cart(
    dish_id: Annotated[str, Field(description="Such as D0001.")],
    quantity: Annotated[int, Field(ge=0, le=MAX_QUANTITY)] = 1,
    mode: Annotated[
        Literal["add", "set"],
        Field(description="add: this many more. set: exactly this many; 0 removes the dish."),
    ] = "add",
    replace_cart: Annotated[
        Flag,
        Field(description="Drop the other restaurant's dishes. Only after the user agrees."),
    ] = False,
    max_total: MaxTotal = None,
    max_eta_minutes: MaxEta = None,
    exclude_allergens: ExcludeAllergens = None,
    diet: DietLimit = None,
) -> CartResult:
    """Add a dish, change its quantity, or remove it. Returns the cart.

    Pass allergies as exclude_allergens and a diet as diet: both are remembered for later calls.
    A dish that breaks a rule is refused. One cart holds dishes of one restaurant.
    """
    return as_user(
        commerce.add_to_cart,
        dish_id=dish_id,
        quantity=quantity,
        mode=mode,
        replace_cart=replace_cart,
        max_total=max_total,
        max_eta_minutes=max_eta_minutes,
        exclude_allergens=exclude_allergens,
        diet=diet,
    )


@mcp.tool(annotations=READS)
def view_cart() -> CartResult:
    """The items in the cart, the total, the delivery time and the active restrictions."""
    return as_user(commerce.view_cart)


@mcp.tool(annotations=WRITES)
def preview_order(
    max_total: MaxTotal = None,
    max_eta_minutes: MaxEta = None,
    allow_over_budget: Annotated[
        Flag,
        Field(description="Only after status over_budget, and the user agreed to go over it."),
    ] = False,
    acknowledge_high_value: Annotated[
        Flag,
        Field(
            description="Only after status needs_high_value_confirmation, and the user said yes "
            "to that amount."
        ),
    ] = False,
    exclude_allergens: ExcludeAllergens = None,
    diet: DietLimit = None,
) -> PreviewResult:
    """Check the cart against every rule. Always call this before place_order. Orders nothing.

    If status is ok it returns a confirmation_id, valid for 10 minutes and for this exact cart.
    Show the user the items, total, delivery time, address and warnings, and ask for a yes.
    """
    return as_user(
        commerce.preview_order,
        max_total=max_total,
        max_eta_minutes=max_eta_minutes,
        allow_over_budget=allow_over_budget,
        acknowledge_high_value=acknowledge_high_value,
        exclude_allergens=exclude_allergens,
        diet=diet,
    )


@mcp.tool(annotations=COMMITS)
def place_order(
    confirmation_id: Annotated[str, Field(description="From the latest preview_order.")],
) -> OrderResult:
    """Place the order that was previewed.

    Call it only after the user has seen that preview and clearly said yes to it.
    """
    return as_user(commerce.place_order, confirmation_id=confirmation_id)


@mcp.tool(annotations=READS)
def track_order(
    order_id: Annotated[int | None, Field(description="Leave out for the latest order.")] = None,
) -> OrderResult:
    """The status of an order: PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED or CANCELLED."""
    return as_user(commerce.track_order, order_id=order_id)


@mcp.tool(annotations=COMMITS)
def cancel_order(
    order_id: Annotated[int, Field(description="From place_order or track_order.")],
) -> OrderResult:
    """Cancel an order the user asked to cancel. Works only while it is PLACED or ACCEPTED."""
    return as_user(commerce.cancel_order, order_id=order_id)


# --- The web app that serves it ---

# Vercel sets these to the hostnames of the deployment (no https://).
VERCEL_HOST_VARS = ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL")


def allowed_hosts() -> list[str]:
    """Hosts /mcp answers on; any other Host header gets a 421."""
    extra = os.environ.get("MCP_ALLOWED_HOSTS", "").split(",")
    vercel = [os.environ.get(name, "") for name in VERCEL_HOST_VARS]
    hosts = [host.strip() for host in extra + vercel if host.strip()]
    return hosts + ["localhost:*", "127.0.0.1:*"]


hosts = allowed_hosts()
mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        allowed_hosts=hosts,
        allowed_origins=[f"https://{host}" for host in hosts]
        + ["http://localhost:*", "http://127.0.0.1:*"],
    ),
)
