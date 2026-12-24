"""The FastAPI app: /api routes, with the MCP server mounted at /mcp."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse

from app.mcp_server import mcp, mcp_app


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # A mounted app's own lifespan never runs, so the MCP server is started here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Say ok only if the database answers."""
    try:
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=15) as conn:
            conn.execute("SELECT 1")
    except (KeyError, psycopg.Error) as error:
        # The error text can hold the database host, so only its type is logged.
        print(f"health check failed: {type(error).__name__}")
        raise HTTPException(503, "database unavailable") from None
    return {"status": "ok", "database": "ok"}


async def ticks() -> AsyncIterator[str]:
    for number in range(1, 6):
        yield f"event: tick\ndata: {number}\n\n"
        await asyncio.sleep(1)


@app.get("/api/stream")
async def stream() -> StreamingResponse:
    """Spike only: five events, one second apart, to show nothing buffers them."""
    return StreamingResponse(
        ticks(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


# Last, because a mount at "/" catches every path not matched above.
# The MCP app serves exactly /mcp.
app.mount("/", mcp_app)
