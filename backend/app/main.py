"""The FastAPI app: /api routes, with the MCP server mounted at /mcp."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import router
from app.genie.routes import router as genie_router
from app.mcp_server import mcp, mcp_app


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # A mounted app's own lifespan never runs, so the MCP server is started here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
def bad_request(_: Request, error: RequestValidationError) -> JSONResponse:
    """Say where and what, but not the input, as FastAPI does by default: it can hold a password,
    or text that cannot be written as UTF-8."""
    detail = [{"loc": problem["loc"], "msg": problem["msg"]} for problem in error.errors()]
    return JSONResponse({"detail": detail}, 422)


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


app.include_router(router)
app.include_router(genie_router)

# Last, because a mount at "/" catches every path not matched above.
# The MCP app serves exactly /mcp.
app.mount("/", mcp_app)
