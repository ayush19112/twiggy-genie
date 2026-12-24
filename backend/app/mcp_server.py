"""The MCP server. For now it has one dummy tool, to prove hosting works."""

import os

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

# Vercel sets these to the hostnames of the deployment (no https://).
VERCEL_HOST_VARS = ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL")


def allowed_hosts() -> list[str]:
    """Hosts /mcp answers on; any other Host header gets a 421."""
    extra = os.environ.get("MCP_ALLOWED_HOSTS", "").split(",")
    vercel = [os.environ.get(name, "") for name in VERCEL_HOST_VARS]
    hosts = [host.strip() for host in extra + vercel if host.strip()]
    return hosts + ["localhost:*", "127.0.0.1:*"]


mcp = MCPServer("twiggy-genie")


@mcp.tool()
def ping(name: str) -> str:
    """Dummy tool: greet the caller."""
    return f"pong, {name}"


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
