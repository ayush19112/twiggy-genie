"""What the model may call, with which arguments, and what it sees of the result.

The commerce functions check every rule again. This file makes sure that what the user said
is in the call, whatever the model wrote, and that only the user can overrule a limit.
"""

from app.policy import DIETS, Restrictions

# The cart is in the prompt, and some providers refuse a tool without arguments (view_cart).
HIDDEN_TOOLS = {"place_order", "view_cart"}
HIDDEN_ARGUMENTS = {
    # Only code sets these, in confirm.py, after the user's yes.
    "allow_over_budget",
    "acknowledge_high_value",
    # These are remembered for the whole cart, so only the user's own words set them.
    "diet",
    "max_total",
    "max_eta_minutes",
}

TAKE_ALLERGENS_AND_DIET = {"search_restaurants", "get_menu", "add_to_cart", "preview_order"}
TAKE_MAX_TOTAL = {"add_to_cart", "preview_order"}
TAKE_MAX_ETA = {"search_restaurants", "add_to_cart", "preview_order"}

# Dropped from the schemas, because every model call pays for them. The server checks ranges.
UNSENT_KEYS = {"anyOf", "default", "title", "minimum", "maximum"}
DISHES_SHOWN = 3  # of each restaurant in a search; free model quotas are small


# --- Before the call ---


def for_model(tools: list[dict]) -> list[dict]:
    """The MCP tools in the format of the model's API, without what it may not use."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                # The first paragraph. The rest is for clients that do not have our prompt.
                "description": " ".join(tool["description"].split("\n\n")[0].split()),
                "parameters": _small_schema(tool["input_schema"]),
            },
        }
        for tool in tools
        if tool["name"] not in HIDDEN_TOOLS
    ]


def _small_schema(schema: dict) -> dict:
    properties = {}
    for name, field in schema.get("properties", {}).items():
        if name in HIDDEN_ARGUMENTS:
            continue
        # "string or null, default null" becomes "string": it can be left out anyway.
        for option in field.get("anyOf", []):
            if option != {"type": "null"}:
                field = {**field, **option}
        kept = {key: value for key, value in field.items() if key not in UNSENT_KEYS}
        properties[name] = kept
    return {"type": "object", "properties": properties, "required": schema.get("required", [])}


def enforce(tool: str, arguments: dict, asked: Restrictions, active: dict) -> dict:
    """The arguments to really send.

    asked: what the user has said in chat. active: that and the profile together, as the last
    result showed it. The model can add an allergy, but not leave one out.
    """
    sent = {
        name: value
        for name, value in arguments.items()
        if name not in HIDDEN_ARGUMENTS and value is not None
    }
    if tool in TAKE_ALLERGENS_AND_DIET:
        allergens = sent.pop("exclude_allergens", [])
        allergens = allergens if isinstance(allergens, list) else [allergens]
        if allergens or asked.allergens:
            sent["exclude_allergens"] = sorted({*map(str, allergens), *asked.allergens})
        if asked.diet != "nonveg":  # which allows everything
            sent["diet"] = asked.diet
    if tool in TAKE_MAX_TOTAL and asked.max_total is not None:
        sent["max_total"] = asked.max_total
    if tool in TAKE_MAX_ETA and asked.max_eta is not None:
        sent["max_eta_minutes"] = asked.max_eta
    if tool == "search_restaurants":
        _cap_price(sent, asked.max_total, active["max_total"])
    return sent


def _cap_price(sent: dict, asked: int | None, budget: int | None) -> None:
    """One dish cannot cost more than the whole order may. The model can ask for less."""
    price = sent.pop("max_price", None)
    if not isinstance(price, int | float):
        price = asked  # with only a profile budget, a search shows dearer dishes too
    if price is not None:
        sent["max_price"] = price if budget is None else min(price, budget)


# --- After the call ---

PASSED = (
    "Every dish listed already passes this user's diet and allergy filters, "
    "so for a Jain user each one is Jain"
)
LOOK_WIDER = "To offer something else, search again without query or cuisine and name one dish"


def shrink(tool: str, result: dict) -> dict:
    """The part of a result the model needs. A confirmation id is never in it."""
    small = {"status": result["status"]}
    if result.get("message"):
        small["message"] = result["message"]
    if tool == "search_restaurants" and "restaurants" in result:
        small["restaurants"] = [_small_restaurant(hit) for hit in result["restaurants"]]
        small["more_restaurants"] = result["more_restaurants"]
        if not small["restaurants"]:  # with results beside them, the model read "none"
            small["excluded"] = result["excluded"]
        hint = PASSED if small["restaurants"] else LOOK_WIDER
        small["message"] = f"{small['message']}. {hint}" if "message" in small else hint
    elif tool == "get_menu" and result.get("restaurant"):
        small["restaurant"] = result["restaurant"]["name"]
        small["dishes"] = [dish_line(dish) for dish in result["dishes"] if dish["allowed"]]
        small["blocked"] = [
            f"{dish['name']}: {dish['blocked_reason']}"
            for dish in result["dishes"]
            if not dish["allowed"]
        ]
    elif "items" in result:
        small["cart"] = cart_line(result)
    elif result.get("order"):
        small["order"] = order_line(result["order"])
    return small


def _small_restaurant(hit: dict) -> dict:
    shown = hit["dishes"][:DISHES_SHOWN]
    return {
        "restaurant": f"{hit['id']} {hit['name']}, {hit['cuisine']}, rated {hit['rating']}",
        "dishes": [dish_line(dish) for dish in shown],
        "more_dishes": len(hit["dishes"]) + hit["more_dishes"] - len(shown),
    }


def dish_line(dish: dict) -> str:
    line = (
        f"{dish['id']} {dish['name']} ₹{dish['price']}, {dish['veg_type']}, "
        f"spice {dish['spice_level']}, {dish['eta_minutes']} min"
    )
    return f"{line}, has {' and '.join(dish['allergens'])}" if dish["allergens"] else line


def items_line(items: list[dict]) -> str:
    return "; ".join(f"{i['quantity']} x {i['dish_id']} {i['name']} at ₹{i['price']}" for i in items)


def cart_line(cart: dict) -> str:
    if not cart["items"]:
        return "empty"
    place = cart["restaurant"]
    return (
        f"{items_line(cart['items'])}. From {place['id']} {place['name']}. "
        f"Total ₹{cart['total']}, {cart['eta_minutes']} min"
    )


def order_line(order: dict) -> str:
    return (
        f"#{order['order_id']} {order['order_status']}, {order['restaurant_name']}: "
        f"{items_line(order['items'])}. Total ₹{order['total']}"
    )


def dishes_in(tool: str, small: dict) -> list[str]:
    """The dish lines of a search or a menu, kept so that "the second one" works next turn."""
    if tool == "search_restaurants":
        return [
            f"{line} ({hit['restaurant'].split(',')[0]})"
            for hit in small.get("restaurants", [])
            for line in hit["dishes"]
        ]
    return small.get("dishes", []) if tool == "get_menu" else []
