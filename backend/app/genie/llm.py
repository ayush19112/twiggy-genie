"""The model client: OpenAI-style chat completions with tools, from Gemini or Groq.

Both providers offer the same API, so one client serves both. Checked on 2026-12-24:
  https://aistudio.google.com/docs/openai  (address, tools)
  https://aistudio.google.com/docs/pricing  (gemini-3.5-flash-lite has a free tier)
  https://console.groq.com/docs/openai  and  https://console.groq.com/docs/models
"""

import json
import os
import secrets
from dataclasses import dataclass

import httpx2

TIMEOUT_SECONDS = 25


@dataclass(frozen=True)
class Provider:
    url: str
    key: str
    model: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict | None  # None: the model did not write a valid JSON object


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: list[ToolCall]
    message: dict  # to send back as it is, so the model sees what it did
    model: str
    prompt_tokens: int
    completion_tokens: int


class ModelError(Exception):
    """The text is safe to show to the user."""

    MESSAGES = {
        "not_configured": "Genie has no model configured, so it cannot chat yet. The menu, the "
        "cart and the MCP server still work.",
        "quota": "Genie has used up its free model quota for now. Nothing was ordered. "
        "Please try again in a minute.",
        "model_unavailable": "The model behind Genie is not answering. Nothing was ordered. "
        "Please try again.",
    }

    def __init__(self, code: str, retry_after: int | None = None):
        super().__init__(self.MESSAGES[code])
        self.code = code
        self.retry_after = retry_after  # seconds


def from_env(transport: httpx2.AsyncBaseTransport | None = None) -> "Model | None":
    """The providers that have a key, Gemini first. None if there is no key at all."""
    env = os.environ.get
    providers = [
        Provider(
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            env("GEMINI_API_KEY", ""),
            env("GEMINI_MODEL") or "gemini-3.5-flash-lite",
        ),
        Provider(
            "https://api.groq.com/openai/v1/chat/completions",
            env("GROQ_API_KEY", ""),
            env("GROQ_MODEL") or "openai/gpt-oss-120b",
        ),
    ]
    providers = [provider for provider in providers if provider.key]
    return Model(providers, transport) if providers else None


class Model:
    """Made anew for each turn. After a failure it moves to the next provider and stays there."""

    def __init__(self, providers: list[Provider], transport=None):
        self.providers = providers
        self.transport = transport  # for tests
        self.quota: ModelError | None = None  # the last 429 of this turn

    async def complete(self, messages: list[dict], tools: list[dict]) -> Reply:
        while True:
            provider = self.providers[0]
            response = await self._post(provider, messages, tools)
            status = response.status_code if response is not None else "no answer"
            if status == 200:
                try:
                    return _read_reply(response.json(), provider.model)
                except (ValueError, LookupError, TypeError, AttributeError):
                    status = "unreadable answer"
            print(f"model {provider.model} failed: {status}")  # the body could hold user text
            if status == 429:
                self.quota = _quota_error(response)
            if len(self.providers) == 1:
                # Quota first, even if it was the other provider's: the user can wait for that.
                raise self.quota or ModelError("model_unavailable")
            self.providers = self.providers[1:]

    async def _post(self, provider, messages, tools) -> httpx2.Response | None:
        body = {
            "model": provider.model,
            "messages": messages,
            "reasoning_effort": "low",  # both providers take it; less thinking, fewer tokens
        }
        if tools:
            body["tools"] = tools
        if "groq" in provider.url:
            body["messages"] = [_without_signatures(message) for message in messages]
        headers = {"Authorization": f"Bearer {provider.key}"}
        async with httpx2.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self.transport) as http:
            try:
                response = await http.post(provider.url, json=body, headers=headers)
                # Groq's answer when its model wrote a broken tool call. Usually fine next time.
                if response.status_code == 400 and "failed_generation" in response.text:
                    response = await http.post(provider.url, json=body, headers=headers)
                return response
            except httpx2.HTTPError:  # a timeout, or no connection
                return None


def _quota_error(response: httpx2.Response) -> ModelError:
    seconds = response.headers.get("retry-after", "")
    return ModelError("quota", int(float(seconds)) if seconds.replace(".", "", 1).isdigit() else None)


def _without_signatures(message: dict) -> dict:
    """Gemini puts a signature in extra_content of a tool call, and wants it back. Only Gemini."""
    if "tool_calls" not in message:
        return message
    calls = [{k: v for k, v in call.items() if k != "extra_content"} for call in message["tool_calls"]]
    return {**message, "tool_calls": calls}


def _read_reply(body: dict, model: str) -> Reply:
    """Raises an ordinary Python error if the body is not what the API promises."""
    message = body["choices"][0]["message"]
    text = (message.get("content") or "").replace("\x00", "")  # Postgres cannot store NUL
    read = [_read_call(call) for call in message.get("tool_calls") or []]
    sent_back = {"role": "assistant", "content": text}
    if read:
        sent_back["tool_calls"] = [raw for _, raw in read]
    usage = body.get("usage") or {}
    return Reply(
        text=text,
        tool_calls=[call for call, _ in read],
        message=sent_back,
        model=model,
        prompt_tokens=usage.get("prompt_tokens") or 0,
        completion_tokens=usage.get("completion_tokens") or 0,
    )


def _read_call(raw: dict) -> tuple[ToolCall, dict]:
    """The call, and the same call as we send it back: always with an id and valid arguments,
    because a provider refuses the whole conversation otherwise."""
    function = raw["function"]
    written = function.get("arguments") or "{}"
    arguments = _object(written)
    call = ToolCall(raw.get("id") or f"call_{secrets.token_hex(6)}", function["name"], arguments)
    function = {**function, "arguments": "{}" if arguments is None else written}
    return call, {**raw, "id": call.id, "function": function}


def _object(text: str) -> dict | None:
    try:
        value = json.loads(text.replace("\\u0000", ""))
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None
