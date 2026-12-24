"""What the model may call, with which arguments, and what it sees of the result.

The commerce functions check every rule again. This file makes sure that what the user said
is in the call, whatever the model wrote, and that only the user can overrule a limit.
"""

from app.policy import DIETS, Restrictions

HIDDEN_TOOLS = {"place_order"}
# Only code sets these, in confirm.py, after the user's yes.
USER_ONLY_FLAGS = {"allow_over_budget", "acknowledge_high_value"}

TAKE_ALLERGENS_AND_DIET = {"search_restaurants", "get_menu", "add_to_cart", "preview_order"}
TAKE_MAX_TOTAL = {"add_to_cart", "preview_order"}
TAKE_MAX_ETA = {"search_restaurants", "add_to_cart", "preview_order"}

# Dropped from the schemas, because every model call pays for them. The server checks ranges.
UNSENT_KEYS = {"anyOf", "default", "title", "minimum", "maximum"}
# The app fills these in, and their names say enough.
SELF_EXPLAINING = {"exclude_allergens", "diet", "max_total", "max_eta_minutes"}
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
        if name in USER_ONLY_FLAGS:
            continue
        # "string or null, default null" becomes "string": it can be left out anyway.
        for option in field.get("anyOf", []):
            if option != {"type": "null"}:
                field = {**field, **option}
        kept = {key: value for key, value in field.items() if key not in UNSENT_KEYS}
        if name in SELF_EXPLAINING:
            kept.pop("description", None)
        properties[name] = kept
    return {"type": "object", "properties": properties, "required": schema.get("required", [])}


def enforce(tool: str, arguments: dict, asked: Restrictions, active: dict) -> dict:
    """The arguments to really send.

    asked: what the user has said in chat. active: that and the profile together, as the last
    result showed it. The model may be stricter than both, never looser.
    """
    sent = {
        name: value
        for name, value in arguments.items()
        if name not in USER_ONLY_FLAGS and value is not None
    }
    if tool in TAKE_ALLERGENS_AND_DIET:
        allergens = sent.get("exclude_allergens", [])
        allergens = allergens if isinstance(allergens, list) else [allergens]
        if allergens or asked.allergens:
            sent["exclude_allergens"] = sorted({*map(str, allergens), *asked.allergens})
        # An unknown diet is left for the server, which answers with the list of valid ones.
        if sent.get("diet", asked.diet) in DIETS:
            diet = min(sent.get("diet", "nonveg"), asked.diet, key=DIETS.index)
            if "diet" in sent or diet != "nonveg":
                sent["diet"] = diet
    if tool in TAKE_MAX_TOTAL:
        _cap(sent, "max_total", asked.max_total, active["max_total"])
    if tool in TAKE_MAX_ETA:
        _cap(sent, "max_eta_minutes", asked.max_eta, active["max_eta_minutes"])
    if tool == "search_restaurants":  # one dish cannot cost more than the whole order may
        _cap(sent, "max_price", asked.max_total, active["max_total"])
    return sent


def _cap(sent: dict, name: str, asked: int | None, active: int | None) -> None:
    """The model's own number counts only if it is below the limit."""
    limit = asked if active is None else active
    value = sent.pop(name, None)
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    if is_number and (limit is None or value < limit):
        sent[name] = value
    elif is_number:
        sent[name] = limit
    elif asked is not None:
        sent[name] = limit


# --- After the call ---


def shrink(tool: str, result: dict) -> dict:
    """The part of a result the model needs. A confirmation id is never in it."""
    small = {"status": result["status"]}
    if result.get("message"):
        small["message"] = result["message"]
    if tool == "search_restaurants" and "restaurants" in result:
        small["restaurants"] = [_small_restaurant(hit) for hit in result["restaurants"]]
        small["more_restaurants"] = result["more_restaurants"]
        small["excluded"] = result["excluded"]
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
