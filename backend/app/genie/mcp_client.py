"""Genie's way to the shop: our own /mcp, over HTTP, with the user's token, like any MCP client."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types.version import LATEST_MODERN_VERSION

TIMEOUT_SECONDS = 20

_listed: list[dict] | None = None  # the tools are the same for everyone, so one list per process


class ToolsDown(Exception):
    """/mcp did not answer."""


def mcp_url() -> str:
    """Never taken from the request's Host header: the user's token is sent there."""
    if url := os.environ.get("GENIE_MCP_URL"):
        return url
    # Vercel sets these, without https://. A preview deployment must call itself, not production.
    production = os.environ.get("VERCEL_ENV") == "production"
    host = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL" if production else "VERCEL_URL")
    return f"https://{host}/mcp" if host else "http://127.0.0.1:8000/mcp"


class Tools:
    def __init__(self, client: Client):
        self._client = client

    async def list(self) -> list[dict]:
        global _listed
        if _listed is None:
            try:
                tools = (await self._client.list_tools()).tools
            except Exception as error:
                raise _down(error) from None
            _listed = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]
        return _listed

    async def call(self, name: str, arguments: dict) -> dict:
        """The tool's result. Bad arguments give status "error" and a message."""
        try:
            result = await self._client.call_tool(name, arguments)
        except Exception as error:
            raise _down(error) from None
        if result.is_error:
            return {"status": "error", "message": result.content[0].text[:500]}
        return result.structured_content


def _down(error: Exception) -> ToolsDown:
    print(f"/mcp failed: {type(error).__name__}")
    return ToolsDown()


@asynccontextmanager
async def connect(token: str) -> AsyncIterator[Tools]:
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx2.AsyncClient(headers=headers, timeout=TIMEOUT_SECONDS) as http:
            transport = streamable_http_client(mcp_url(), http_client=http)
            # Naming the version skips the handshake. It is our own server, so we know what it
            # speaks.
            # validate_tool_results would list the tools again after each new connection.
            async with Client(
                transport, mode=LATEST_MODERN_VERSION, validate_tool_results=False
            ) as client:
                yield Tools(client)
    except ExceptionGroup as group:
        # The SDK runs the transport in a task group, so a lost connection also comes out here.
        if group.subgroup(httpx2.HTTPError):
            raise _down(group) from None
        raise
