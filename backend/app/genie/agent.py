"""The agent: ask the model, run the tools it calls, give it the results, repeat."""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable

from app.genie import confirm, llm, mcp_client, store, tools
from app.genie.mcp_client import Tools, ToolsDown
from app.genie.prompt import system_prompt
from app.genie.store import Turn
from app.genie.stream import Event, Out

MAX_STEPS = 8  # model calls in one turn
MAX_CALLS_PER_STEP = 5
TURN_SECONDS = 50

# "don't cancel", "do not want to cancel", "don't want my order cancelled"
_DO_NOT_CANCEL = (
    r"\b(?:don'?t|didn'?t|not|never|no need)\s+"
    r"(?:(?:want|ask|mean|to|you|please|ever|just|yet|it|my|this|the|order)\s+)*cancel\w*"
)

_running: set[asyncio.Task] = set()  # asyncio itself keeps only a weak reference


async def run_turn(turn: Turn, model: llm.Model | None) -> AsyncIterator[Event]:
    """The events of the answer. The last one is always "done".

    The work is its own task, so a closed browser tab should not stop it half way in an order.
    Not tested on Vercel, which may end the function when the browser goes away.
    """
    out = Out()
    task = asyncio.create_task(_work(turn, model, out))
    _running.add(task)
    task.add_done_callback(_running.discard)
    while (event := await out.queue.get()) is not None:
        yield event


async def _work(turn: Turn, model: llm.Model | None, out: Out) -> None:
    started = time.monotonic()
    try:
        await _answer(turn, model, out)
    except Exception as error:  # the user must get an answer, and "done", in every case
        print(f"genie turn failed: {type(error).__name__}")
        _fail(out, "internal", "Something went wrong on our side. Please check your cart and orders.")
    try:
        await asyncio.to_thread(store.save_answer, turn, out.text, out.events, out.dishes)
    except Exception as error:
        print(f"saving the answer failed: {type(error).__name__}")
    duration = round((time.monotonic() - started) * 1000)
    out.queue.put_nowait(Event("done", {**out.counts, "duration_ms": duration}))
    out.queue.put_nowait(None)


def _fail(out: Out, code: str, message: str, retry_after: int | None = None) -> None:
    out.send("error", code=code, message=message, retry_after=retry_after)


async def _answer(turn: Turn, model: llm.Model | None, out: Out) -> None:
    if turn.ask_which_allergy:
        out.say(confirm.WHICH_ALLERGY)
        return
    if turn.new_unfiltered_allergy:
        out.say(confirm.CANNOT_CHECK)
    if model is None and not turn.said_yes_to:
        error = llm.ModelError("not_configured")
        _fail(out, error.code, str(error))
        return

    problem = None
    try:
        async with mcp_client.connect(turn.token) as mcp:
            # Caught inside: an exception that leaves the `async with` is wrapped in a group.
            try:
                if turn.said_yes_to:
                    await confirm.answer_yes(turn, mcp, out, turn.said_yes_to)
                else:
                    await _loop(turn, model, mcp, out)
            except (llm.ModelError, ToolsDown, TimeoutError) as error:
                problem = error
    except ToolsDown as error:  # closing a connection that was lost
        problem = problem or error
    if isinstance(problem, llm.ModelError):
        _fail(out, problem.code, str(problem), problem.retry_after)
    elif isinstance(problem, TimeoutError):
        out.say(
            "This is taking too long, so I stopped here. Nothing was ordered. Please check your "
            "cart and tell me how you want to go on."
        )
    elif problem:
        _fail(out, "tools_unavailable", "The shop is not answering. Please try again.")


async def _in_time(deadline: float, work: Awaitable):
    """TimeoutError at the deadline. Used for the slow calls only, one by one, so that saving a
    question and showing it can never be cut in two."""
    async with asyncio.timeout_at(deadline):
        return await work


async def _loop(turn: Turn, model: llm.Model, mcp: Tools, out: Out) -> None:
    deadline = asyncio.get_running_loop().time() + TURN_SECONDS
    offered = tools.for_model(await _in_time(deadline, mcp.list()))
    messages = [
        {"role": "system", "content": system_prompt(turn)},
        *turn.history,
        {"role": "user", "content": turn.text},
    ]
    for _ in range(MAX_STEPS):
        reply = await _in_time(deadline, model.complete(messages, offered))
        out.counts["model_calls"] += 1
        out.counts["prompt_tokens"] += reply.prompt_tokens
        out.counts["completion_tokens"] += reply.completion_tokens
        out.counts["model"] = reply.model

        if reply.text.strip():
            out.say(reply.text.strip())
        if not reply.tool_calls:
            if not reply.text.strip():
                out.say("Sorry, I did not get that. Could you say it in another way?")
            return
        messages.append(reply.message)
        for number, call in enumerate(reply.tool_calls):
            if number < MAX_CALLS_PER_STEP:
                small = await _run_call(turn, mcp, out, call, deadline)
            else:  # each call still needs an answer
                small = _refusal("too many tool calls at once")
            if small is None:  # the user has been asked to confirm, and it is their turn
                return
            content = json.dumps(small, ensure_ascii=False)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
    out.say("I stopped here because this took too many steps. Tell me how you want to go on.")


def _asks_to_cancel(text: str) -> bool:
    text = text.lower().replace("’", "'")  # phones type a curly apostrophe
    return "cancel" in re.sub(_DO_NOT_CANCEL, " ", text)


def _refusal(message: str) -> dict:
    return {"status": "not_available", "message": message}


async def _run_call(
    turn: Turn, mcp: Tools, out: Out, call: llm.ToolCall, deadline: float
) -> dict | None:
    """What to tell the model, or None if a preview was shown and the turn is over."""
    refused = None
    if call.arguments is None:
        refused = {"status": "error", "message": "the arguments are not a JSON object"}
    elif call.name == "view_cart":
        refused = _refusal("the cart is in your instructions, and in each add_to_cart result")
    elif call.name in tools.HIDDEN_TOOLS:
        refused = _refusal("only the app places orders, after the user's yes to preview_order")
    elif call.name == "cancel_order" and not _asks_to_cancel(turn.text):
        refused = _refusal('the user must ask for it with the word "cancel"')
    if refused:
        out.send("tool_result", id=call.id, name=call.name, status=refused["status"], result=refused)
        return refused

    arguments = tools.enforce(
        call.name, call.arguments, turn.asked, turn.cart["active_restrictions"]
    )
    out.send("tool_call", id=call.id, name=call.name, arguments=arguments)
    out.counts["tool_calls"] += 1
    result = await _in_time(deadline, mcp.call(call.name, arguments))
    small = tools.shrink(call.name, result)
    if call.name == "search_restaurants":
        # So the model can name the limit that emptied a search.
        small["applied"] = {k: v for k, v in arguments.items() if k.startswith("max_")}
    out.send("tool_result", id=call.id, name=call.name, status=result["status"], result=small)
    out.dishes = tools.dishes_in(call.name, small) or out.dishes

    if "active_restrictions" in result:
        turn.cart = {**turn.cart, "active_restrictions": result["active_restrictions"]}
    if call.name == "add_to_cart" and "items" in result:
        out.send("cart", **result)
    if result.get("order"):
        out.send("order_status", **result["order"])
    if call.name == "preview_order" and await confirm.ask(turn, out, result):
        return None
    return small
