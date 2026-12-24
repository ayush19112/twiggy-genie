"""The MCP server, through the SDK's own client over HTTP."""

import asyncio

import httpx2
import pytest
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from app.mcp_server import VERCEL_HOST_VARS, allowed_hosts

TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
HEADERS = {"Accept": "application/json, text/event-stream"}


def eval_token(server, **changes):
    profile = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", **changes}
    return httpx2.post(f"{server}/api/eval/token", json=profile, timeout=60).json()["token"]


def with_client(server, token, use, mode="auto"):
    """Connect as this user and run `use(client)`."""

    async def run():
        headers = {"Authorization": f"Bearer {token}"}
        async with httpx2.AsyncClient(headers=headers, timeout=60) as http:
            transport = streamable_http_client(f"{server}/mcp", http_client=http)
            async with Client(transport, mode=mode) as client:
                return await use(client)

    return asyncio.run(run())


async def call(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


@pytest.mark.parametrize("token", [None, "nope"])
def test_no_or_bad_token_is_401(server, token):
    headers = HEADERS if token is None else {**HEADERS, "Authorization": f"Bearer {token}"}
    response = httpx2.post(f"{server}/mcp", json=LIST_TOOLS, headers=headers)
    assert response.status_code == 401
    # No resource_metadata: that would send clients into an OAuth sign-in we do not have.
    assert response.headers["www-authenticate"].startswith("Bearer ")
    assert "resource_metadata" not in response.headers["www-authenticate"]


def test_no_oauth_metadata_is_served(server):
    for name in ("oauth-protected-resource/mcp", "oauth-protected-resource"):
        assert httpx2.get(f"{server}/.well-known/{name}").status_code == 404


def test_unknown_host_is_refused(server):
    headers = {**HEADERS, "Authorization": f"Bearer {eval_token(server)}", "Host": "evil.example"}
    assert httpx2.post(f"{server}/mcp", json=LIST_TOOLS, headers=headers).status_code == 421


def test_allowed_hosts_come_from_the_environment(monkeypatch):
    for name in VERCEL_HOST_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "a.example, b.example")
    monkeypatch.setenv("VERCEL_URL", "c.example")
    assert allowed_hosts()[:3] == ["a.example", "b.example", "c.example"]


@pytest.mark.parametrize("mode", ["auto", "legacy"])  # legacy: the handshake older clients use
def test_lists_eight_described_tools(server, mode):
    async def use(client):
        return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in with_client(server, eval_token(server), use, mode)}
    assert tools.keys() == TOOLS
    for tool in tools.values():
        assert tool.description
        assert {"status", "message", "active_restrictions"} <= tool.output_schema["properties"].keys()
        assert tool.input_schema["additionalProperties"] is False
    assert tools["cancel_order"].input_schema["required"] == ["order_id"]
    assert "required" not in tools["track_order"].input_schema


def test_full_order(server):
    async def use(client):
        found = await call(client, "search_restaurants", query="dosa", exclude_allergens=["peanut"])
        assert found["active_restrictions"]["allergens"] == ["peanut"]
        dish = found["restaurants"][0]["dishes"][0]
        menu = await call(client, "get_menu", restaurant_id=found["restaurants"][0]["id"])
        assert dish["id"] in [d["id"] for d in menu["dishes"] if d["allowed"]]

        await call(client, "add_to_cart", dish_id=dish["id"], quantity=2)
        cart = await call(client, "view_cart")
        assert cart["total"] == 2 * dish["price"]
        preview = await call(client, "preview_order")
        assert (preview["status"], preview["total"]) == ("ok", cart["total"])

        placed = await call(client, "place_order", confirmation_id=preview["confirmation_id"])
        order_id = placed["order"]["order_id"]
        again = await call(client, "place_order", confirmation_id=preview["confirmation_id"])
        assert again["status"] == "confirmation_used"

        tracked = await call(client, "track_order")
        assert (tracked["order"]["order_id"], tracked["order"]["order_status"]) == (
            order_id,
            "PLACED",
        )
        cancelled = await call(client, "cancel_order", order_id=order_id)
        assert cancelled["order"]["order_status"] == "CANCELLED"
        return order_id

    token = eval_token(server)
    order_id = with_client(server, token, use)
    # The same user over REST.
    headers = {"Authorization": f"Bearer {token}"}
    orders = httpx2.get(f"{server}/api/orders", headers=headers, timeout=60).json()
    assert [(o["order_id"], o["order_status"], len(o["items"])) for o in orders] == [
        (order_id, "CANCELLED", 1)
    ]


def test_what_a_refusal_saves_is_kept(server):
    async def use(client):
        first = await call(client, "add_to_cart", dish_id="D0001", max_total=1)
        assert first["status"] == "ok"
        # Not honoured before the user was told, and honoured after: so the refusal was committed.
        statuses = [
            (await call(client, "preview_order", allow_over_budget=True))["status"] for _ in "12"
        ]
        assert statuses == ["over_budget", "ok"]
        # A refused dish still saves the allergy that was sent with it.
        await call(client, "add_to_cart", dish_id="D9999", exclude_allergens=["egg"])
        return await call(client, "view_cart")

    token = eval_token(server)
    assert with_client(server, token, use)["active_restrictions"]["allergens"] == ["egg"]

    # Only the user can take it back, over REST. The cart stays.
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{server}/api/cart/restrictions"
    cart = httpx2.delete(url, headers=headers, timeout=60).json()
    assert cart["active_restrictions"] == {
        "diet": "nonveg",
        "allergens": [],
        "max_total": None,
        "max_eta_minutes": None,
    }
    assert [item["dish_id"] for item in cart["items"]] == ["D0001"]


@pytest.mark.parametrize(
    ("tool", "arguments", "says"),
    [
        # A misspelt safety argument must not be dropped in silence.
        ("search_restaurants", {"allergens": ["peanut"]}, "allergens"),
        ("search_restaurants", {"exclude_allergens": ["nuts"]}, "tree_nut"),
        ("search_restaurants", {"diet": "vegan"}, "jain"),
        ("add_to_cart", {"dish_id": "D0001", "quantity": -1}, "quantity"),
        ("cancel_order", {}, "order_id"),
    ],
)
def test_bad_arguments_are_an_error_that_explains(server, tool, arguments, says):
    async def use(client):
        return await client.call_tool(tool, arguments)

    result = with_client(server, eval_token(server), use)
    assert result.is_error
    assert says in result.content[0].text


def test_null_for_an_optional_boolean_means_false(server):
    async def use(client):
        await call(client, "search_restaurants", query="dosa", veg_only=None)
        await call(client, "add_to_cart", dish_id="D0001", replace_cart=None, max_total=1)
        flags = {"allow_over_budget": None, "acknowledge_high_value": None}
        return [(await call(client, "preview_order", **flags))["status"] for _ in "12"]

    assert with_client(server, eval_token(server), use) == ["over_budget", "over_budget"]


def test_max_price_names_the_tools_that_take_max_total(server):
    async def use(client):
        return {tool.name: tool.input_schema for tool in (await client.list_tools()).tools}

    schemas = with_client(server, eval_token(server), use)
    search = schemas["search_restaurants"]["properties"]
    assert "max_total" not in search
    assert "max_total in add_to_cart or preview_order" in search["max_price"]["description"]


def test_users_do_not_see_each_other(server):
    async def order(client):
        await call(client, "add_to_cart", dish_id="D0001")
        preview = await call(client, "preview_order")
        placed = await call(client, "place_order", confirmation_id=preview["confirmation_id"])
        return placed["order"]["order_id"]

    order_id = with_client(server, eval_token(server), order)

    async def snoop(client):
        return [
            (await call(client, "view_cart"))["items"],
            (await call(client, "track_order", order_id=order_id))["status"],
            (await call(client, "cancel_order", order_id=order_id))["status"],
        ]

    assert with_client(server, eval_token(server), snoop) == [[], "not_found", "not_found"]
