import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp_server import VERCEL_HOST_VARS, allowed_hosts

LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture(scope="module")
def client():
    # The MCP session manager can start only once, so all tests share one client.
    with TestClient(app, base_url="http://localhost:8000") as client:
        yield client


def test_lists_and_calls_the_tool(client):
    listed = client.post("/mcp", json=LIST_TOOLS, headers=HEADERS)
    assert [tool["name"] for tool in listed.json()["result"]["tools"]] == ["ping"]

    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "ping", "arguments": {"name": "genie"}},
    }
    called = client.post("/mcp", json=call, headers=HEADERS)
    assert called.json()["result"]["content"][0]["text"] == "pong, genie"


def test_unknown_host_is_refused(client):
    response = client.post("/mcp", json=LIST_TOOLS, headers={**HEADERS, "Host": "evil.example"})
    assert response.status_code == 421


def test_allowed_hosts_come_from_the_environment(monkeypatch):
    for name in VERCEL_HOST_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "a.example, b.example")
    monkeypatch.setenv("VERCEL_URL", "c.example")
    assert allowed_hosts()[:3] == ["a.example", "b.example", "c.example"]
