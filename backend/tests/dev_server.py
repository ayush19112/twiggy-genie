"""DEVELOPMENT ONLY: the backend on port 8000 with a made-up model and the test database.

For trying the web app without a model key. Nothing in app/ knows about this file, and
.vercelignore keeps backend/tests out of every deployment. From backend/:

    uv run --env-file .env python -m tests.dev_server

What the made-up model does depends on a word in the message:
    hello          only text
    quota, nokey   the error for a used-up quota, or for no model key
    where          track_order
    cancel         cancel_order, for the newest order
    six            6 of the dish, which is above 2,000 rupees
    browse         search only
    anything else  search for it, add the first dish found, preview the order
Orders go through their stages in about a minute, unless ORDER_STAGE_SECONDS is set.
"""

import asyncio
import json
import os
import re

import uvicorn

from app.genie import llm
from tests.conftest import NAME, check_is_test_database, read_test_url

THINKING_SECONDS = 0.8
# Words of the message that are not part of the dish's name.
FILLER = r"\b(order|browse|six|a|an|the|for|two|please|no \w+|under \d+|in \d+ minutes)\b|[^\w\s]"


class DevModel:
    async def complete(self, messages: list[dict], tools: list[dict]) -> llm.Reply:
        await asyncio.sleep(THINKING_SECONDS)
        start = max(i for i, message in enumerate(messages) if message["role"] == "user")
        text = messages[start]["content"].lower()
        results = [m["content"] for m in messages[start:] if m["role"] == "tool"]
        next_step = choose(text, results, messages[0]["content"])
        if isinstance(next_step, str):
            return llm.Reply(next_step, [], {"role": "assistant", "content": next_step}, "dev", 0, 0)
        name, arguments = next_step
        call = llm.ToolCall(f"dev-{len(results)}", name, arguments)
        function = {"name": name, "arguments": json.dumps(arguments)}
        raw = {"id": call.id, "type": "function", "function": function}
        message = {"role": "assistant", "content": "", "tool_calls": [raw]}
        return llm.Reply("", [call], message, "dev", 0, 0)


def choose(text: str, results: list[str], system: str) -> str | tuple[str, dict]:
    """A text to say, or a tool to call. `results` are the tool results of this turn so far."""
    if "quota" in text:
        raise llm.ModelError("quota", 20)
    if "nokey" in text:
        raise llm.ModelError("not_configured")
    if "hello" in text:
        return "Hello. Tell me a dish, a cuisine or a price, and I will look for it."
    if "where" in text:
        return "That is the latest I know." if results else ("track_order", {})
    if "cancel" in text:
        order = re.search(r"#(\d+)", system)
        if results or not order:
            return "That is all I can do about it."
        return "cancel_order", {"order_id": int(order[1])}

    if not results:
        query = " ".join(re.sub(FILLER, " ", text).split())
        return "search_restaurants", {"query": query}
    if len(results) == 1:
        dish = re.search(r"D\d{4}", results[0])
        if not dish:
            return "I found nothing that fits. Try another dish."
        if "browse" in text:
            return "These are the places I found. Tell me which dish you want."
        return "add_to_cart", {"dish_id": dish[0], "quantity": 6 if "six" in text else 1}
    if len(results) == 2 and '"status": "ok"' in results[1]:
        return "preview_order", {}
    return "I could not do that. The reason is in the last tool call."


if __name__ == "__main__":
    url = read_test_url()
    check_is_test_database(url)
    os.environ["DATABASE_URL"] = url
    os.environ.pop("GENIE_MCP_URL", None)  # its default is this server
    os.environ.setdefault("ORDER_STAGE_SECONDS", "20,15,15,15")
    llm.from_env = DevModel

    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=8000)
