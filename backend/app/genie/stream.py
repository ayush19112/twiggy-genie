"""The events of one turn: sent to the browser as they happen, and kept to be saved."""

import asyncio
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    type: str  # text, tool_call, tool_result, cart, preview, order_status, error or done
    data: dict


class Out:
    def __init__(self):
        self.queue: asyncio.Queue[Event | None] = asyncio.Queue()  # None: the turn is over
        self.texts: list[str] = []
        self.events: list[dict] = []
        self.dishes: list[str] = []
        self.counts = {
            "model_calls": 0,
            "tool_calls": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "model": None,
        }

    def send(self, type: str, **data) -> None:
        self.events.append({"type": type, "data": data})
        self.queue.put_nowait(Event(type, data))

    def say(self, text: str) -> None:
        """Stream a paragraph in small pieces. The browser joins the pieces as they are."""
        if self.texts:
            self.queue.put_nowait(Event("text", {"text": "\n\n"}))
        self.texts.append(text)
        for piece in re.findall(r"(?:\S+\s*|\s+){1,4}", text):
            self.queue.put_nowait(Event("text", {"text": piece}))

    @property
    def text(self) -> str:
        return "\n\n".join(self.texts)
