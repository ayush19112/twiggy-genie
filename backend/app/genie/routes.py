"""The chat routes. A message is answered with a stream of server-sent events (SSE)."""

import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, StringConstraints

from app.api import read_token, signed_in
from app.genie import llm, store
from app.genie.agent import run_turn

router = APIRouter(prefix="/api/chats")

# Not blank, not huge, and no NUL, which Postgres cannot store.
MessageText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$"),
]


class NewMessage(BaseModel):
    text: MessageText


class Confirm(BaseModel):
    pending_id: str  # from the preview event, so an old card cannot confirm a newer order


class Chat(BaseModel):
    chat_id: int
    created_at: datetime


class ChatId(BaseModel):
    chat_id: int


@router.post("")
def new_chat(request: Request) -> ChatId:
    with signed_in(request) as (conn, user):
        return ChatId(chat_id=store.new_chat(conn, user))


@router.get("")
def list_chats(request: Request) -> list[Chat]:
    """The latest 20, newest first."""
    with signed_in(request) as (conn, user):
        return [Chat(**row) for row in store.list_chats(conn, user)]


@router.get("/{chat_id}/messages")
def read_chat(request: Request, chat_id: int) -> dict:
    with signed_in(request) as (conn, user):
        chat = store.read_chat(conn, user, chat_id)
    if chat is None:
        raise HTTPException(404, "no such chat")
    return chat


@router.post("/{chat_id}/messages")
def send_message(request: Request, chat_id: int, body: NewMessage) -> StreamingResponse:
    return _answer(request, chat_id, body.text)


@router.post("/{chat_id}/confirm")
def confirm(request: Request, chat_id: int, body: Confirm) -> StreamingResponse:
    """The Confirm button: the same as saying yes, but only to this one question."""
    return _answer(request, chat_id, "yes", body.pending_id)


def _answer(
    request: Request, chat_id: int, text: str, pending_id: str | None = None
) -> StreamingResponse:
    try:
        # This transaction ends here, before Genie calls /mcp.
        with signed_in(request) as (conn, user):
            turn = store.open_turn(conn, user, read_token(request), chat_id, text, pending_id)
    except store.NotOpen:
        raise HTTPException(409, "this question is no longer open") from None
    if turn is None:
        raise HTTPException(404, "no such chat")
    return StreamingResponse(
        _as_sse(run_turn(turn, llm.from_env())),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _as_sse(events: AsyncIterator) -> AsyncIterator[str]:
    async for event in events:
        yield f"event: {event.type}\ndata: {json.dumps(event.data)}\n\n"
