"""The model client, against a made-up HTTP server. No key and no network."""

import asyncio
import json

import httpx2
import pytest

from app.genie import llm

ANSWER = {
    "choices": [{"message": {"role": "assistant", "content": "hello"}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 3},
}
CALL = {
    "id": "c1",
    "type": "function",
    "function": {"name": "view_cart", "arguments": "{}"},
    "extra_content": {"google": {"thought_signature": "sig"}},
}


@pytest.fixture(autouse=True)
def both_keys(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("GROQ_API_KEY", "q-key")
    for name in ("GEMINI_MODEL", "GROQ_MODEL"):
        monkeypatch.delenv(name, raising=False)


def ask(answer, messages=(), times=1):
    """Run `times` completions; `answer(request)` plays the provider."""

    async def run():
        model = llm.from_env(httpx2.MockTransport(answer))
        return [await model.complete(list(messages), []) for _ in range(times)]

    return asyncio.run(run())


def test_no_key_means_no_model(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert llm.from_env() is None


def test_gemini_is_first():
    seen = []

    def answer(request):
        seen.append(request)
        return httpx2.Response(200, json=ANSWER)

    [reply] = ask(answer)
    assert (reply.text, reply.prompt_tokens, reply.completion_tokens) == ("hello", 10, 3)
    [request] = seen
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert request.headers["authorization"] == "Bearer g-key"


@pytest.mark.parametrize("status", [429, 500, 503])
def test_falls_back_and_stays_there(status):
    hosts = []

    def answer(request):
        hosts.append(request.url.host)
        busy = "google" in request.url.host
        return httpx2.Response(status if busy else 200, json=ANSWER)

    replies = ask(answer, times=2)
    assert [reply.model for reply in replies] == ["openai/gpt-oss-120b"] * 2
    # Not back to Gemini in the same turn: it would refuse Groq's unsigned tool calls.
    assert hosts == ["generativelanguage.googleapis.com", "api.groq.com", "api.groq.com"]


def test_a_timeout_falls_back():
    def answer(request):
        if "google" in request.url.host:
            raise httpx2.ReadTimeout("slow")
        return httpx2.Response(200, json=ANSWER)

    assert ask(answer)[0].text == "hello"


def test_quota_used_up_everywhere():
    def answer(request):
        return httpx2.Response(429, headers={"retry-after": "12"}, json={"error": "secret detail"})

    with pytest.raises(llm.ModelError) as caught:
        ask(answer)
    assert (caught.value.code, caught.value.retry_after) == ("quota", 12)
    assert "secret" not in str(caught.value)


def test_other_failures_are_not_called_quota():
    with pytest.raises(llm.ModelError) as caught:
        ask(lambda request: httpx2.Response(503))
    assert caught.value.code == "model_unavailable"


@pytest.mark.parametrize("groq", [{"status_code": 503}, {"status_code": 200, "text": "<html>"}])
def test_quota_is_reported_when_the_fallback_fails_in_another_way(groq):
    def answer(request):
        if "google" in request.url.host:
            return httpx2.Response(429, headers={"retry-after": "12"})
        return httpx2.Response(**groq)

    with pytest.raises(llm.ModelError) as caught:
        ask(answer)
    assert (caught.value.code, caught.value.retry_after) == ("quota", 12)


def test_quota_is_reported_when_the_fallback_fails_in_a_later_step():
    groq = [httpx2.Response(200, json=ANSWER), httpx2.Response(503)]

    def answer(request):
        if "google" in request.url.host:
            return httpx2.Response(429, headers={"retry-after": "12"})
        return groq.pop(0)

    with pytest.raises(llm.ModelError) as caught:
        ask(answer, times=2)
    assert (caught.value.code, caught.value.retry_after) == ("quota", 12)
    assert groq == []


def test_a_broken_tool_call_is_tried_once_more(monkeypatch):
    # Groq answers 400 when its model writes a tool call that is not valid.
    monkeypatch.delenv("GEMINI_API_KEY")
    answers = [
        httpx2.Response(400, json={"error": {"failed_generation": "{"}}),
        httpx2.Response(200, json=ANSWER),
    ]
    assert ask(lambda request: answers.pop(0))[0].text == "hello"


def test_tool_calls_and_gemini_signatures():
    def answer(request):
        message = {"role": "assistant", "content": None, "tool_calls": [CALL]}
        return httpx2.Response(200, json={"choices": [{"message": message}]})

    [reply] = ask(answer)
    [call] = reply.tool_calls
    assert (call.id, call.name, call.arguments) == ("c1", "view_cart", {})
    assert reply.message["tool_calls"] == [CALL]  # Gemini wants its signature back

    # Groq must not get Gemini's own field.
    bodies = []

    def busy_gemini(request):
        if "google" in request.url.host:
            return httpx2.Response(429)
        bodies.append(json.loads(request.content))
        return httpx2.Response(200, json=ANSWER)

    ask(busy_gemini, messages=[reply.message])
    [sent] = bodies[0]["messages"][0]["tool_calls"]
    assert "extra_content" not in sent
    assert sent["function"] == CALL["function"]


def reply_to(**changes):
    call = {**CALL, **changes}

    def answer(request):
        message = {"role": "assistant", "tool_calls": [call, call]}
        return httpx2.Response(200, json={"choices": [{"message": message}]})

    return ask(answer)[0]


@pytest.mark.parametrize("raw, arguments", [("[1", None), ("[1]", None), ("", {}), (None, {})])
def test_bad_arguments_are_not_sent_back(raw, arguments):
    reply = reply_to(function={"name": "view_cart", "arguments": raw})
    assert reply.tool_calls[0].arguments == arguments
    assert reply.message["tool_calls"][0]["function"] == {"name": "view_cart", "arguments": "{}"}


@pytest.mark.parametrize("given", ["", None])
def test_a_call_without_an_id_gets_one(given):
    reply = reply_to(id=given)
    ids = [call.id for call in reply.tool_calls]
    assert all(ids) and len(set(ids)) == 2
    assert [call["id"] for call in reply.message["tool_calls"]] == ids


@pytest.mark.parametrize(
    "bad", [{"text": "<html>"}, {"json": {"choices": []}}, {"json": {"choices": [{}]}}, {"json": []}]
)
def test_an_unreadable_answer_falls_back(bad):
    def answer(request):
        if "google" in request.url.host:
            return httpx2.Response(200, **bad)
        return httpx2.Response(200, json=ANSWER)

    assert ask(answer)[0].model == "openai/gpt-oss-120b"
    with pytest.raises(llm.ModelError) as caught:
        ask(lambda request: httpx2.Response(200, **bad))
    assert caught.value.code == "model_unavailable"
