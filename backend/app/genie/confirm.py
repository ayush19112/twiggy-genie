"""Previews, the user's yes, and place_order. No model takes part in anything here.

The questions, by the status that preview_order answers:
  ok                             -> "place"       yes places the order
  over_budget                    -> "over_budget" yes previews again with allow_over_budget
  needs_high_value_confirmation  -> "first_yes"   yes leads to the second question
                                 -> "high_value"  yes previews with acknowledge_high_value,
                                                  and places the order
Saying yes to going over the budget counts as the first of the two yeses above ₹2,000.
"""

import asyncio

from app.genie import store
from app.genie.mcp_client import Tools, ToolsDown
from app.genie.store import Pending, Turn
from app.genie.stream import Out
from app.genie.tools import shrink
from app.policy import HIGH_VALUE

ASKABLE = {"ok", "over_budget", "needs_high_value_confirmation"}

CANNOT_CHECK = (
    "I can filter only dairy, egg, gluten, peanut, shellfish, soy and tree nuts. I cannot check "
    "dishes for any other allergy, so please ask the restaurant before you eat."
)
WHICH_ALLERGY = (
    "Which food are you allergic to? I can filter only dairy, egg, gluten, peanut, shellfish, soy "
    "and tree nuts. I cannot check dishes for anything else."
)

NEWER_MESSAGE = "You have written something new, so I left this order as it is. Nothing is ordered."

# Why place_order refused, when showing the order again can help.
ASK_AGAIN = {
    "confirmation_stale": "Your cart or address changed after I showed you the order, so I have "
    "not placed it. This is how it looks now.",
    "confirmation_expired": "That was more than 10 minutes ago, so I have not placed the order. "
    "Here it is again.",
    "over_budget": "The total is now over your limit, so I have not placed the order.",
    "needs_high_value_confirmation": "The total has gone up, so I have not placed the order.",
}


async def run_tool(tools: Tools, out: Out, name: str, arguments: dict, shown: dict) -> dict:
    """Call a tool from code. The trace shows `shown`, which leaves the confirmation id out."""
    call_id = f"code-{len(out.events)}"
    out.send("tool_call", id=call_id, name=name, arguments=shown)
    out.counts["tool_calls"] += 1
    result = await tools.call(name, arguments)
    small = shrink(name, result)
    out.send("tool_result", id=call_id, name=name, status=result["status"], result=small)
    return result


async def _preview(tools: Tools, out: Out, **flags) -> dict:
    flags = {name: True for name, is_set in flags.items() if is_set}
    return await run_tool(tools, out, "preview_order", flags, flags)


async def ask(turn: Turn, out: Out, preview: dict, said_yes: bool = False) -> bool:
    """Show the preview and ask its question, which ends the turn. False if the preview was
    refused, so there is nothing to ask.

    said_yes: the user has just said yes to this same cart and address.
    """
    if preview["status"] not in ASKABLE:
        return False
    total = f"₹{preview['total']:,}"
    if preview["status"] == "ok":
        kind = "place"
        question = f"Shall I place this order for {total}? Say yes to confirm."
    elif preview["status"] == "over_budget":
        kind = "over_budget"
        limit = preview["active_restrictions"]["max_total"]
        question = (
            f"This comes to {total}, which is over your limit of ₹{limit:,}. Nothing is ordered. "
            "Do you want to go over it?"
        )
    elif said_yes:
        kind = "high_value"
        question = (
            f"This is {total}, above ₹{HIGH_VALUE:,}. Are you sure? If you say yes, I will place "
            "the order."
        )
    else:
        kind = "first_yes"
        question = (
            f"Do you want this order for {total}? It is above ₹{HIGH_VALUE:,}, so I will ask you "
            "once more before I place it."
        )
    pending = Pending(
        ask=kind,
        confirmation_id=preview["confirmation_id"],
        agreed_over_budget=said_yes and kind == "high_value" and _is_over_limit(preview),
        items=preview["items"],
        address=preview["address"],
    )
    if not await asyncio.to_thread(store.save_pending, turn, pending):
        out.say(NEWER_MESSAGE)
        return True
    card = {name: value for name, value in preview.items() if name not in ("confirmation_id", "message")}
    out.send("preview", **card, ask=kind, pending_id=pending.pending_id)
    out.say(f"{question} {CANNOT_CHECK}" if turn.unfiltered_allergy else question)
    return True


def _is_over_limit(preview: dict) -> bool:
    limit = preview["active_restrictions"]["max_total"]
    return limit is not None and preview["total"] > limit


async def answer_yes(turn: Turn, tools: Tools, out: Out, pending: Pending) -> None:
    if pending.ask == "place":
        await _place(turn, tools, out, pending.confirmation_id)
        return
    preview = await _preview(
        tools,
        out,
        allow_over_budget=pending.ask == "over_budget" or pending.agreed_over_budget,
        acknowledge_high_value=pending.ask == "high_value",
    )
    # The yes was for the cart and address the user saw. If either is new, it does not count.
    same_order = (preview.get("items"), preview.get("address")) == (pending.items, pending.address)
    if pending.ask == "high_value" and preview["status"] == "ok" and same_order:
        await _place(turn, tools, out, preview["confirmation_id"])
        return
    if not same_order:
        out.say("Your cart or address changed after I showed you the order. This is how it looks now.")
    if not await ask(turn, out, preview, said_yes=same_order):
        out.say(f"I have not placed the order: {preview['message']}.")


async def _place(turn: Turn, tools: Tools, out: Out, confirmation_id: str) -> None:
    if not await asyncio.to_thread(store.still_yes, turn):
        out.say(NEWER_MESSAGE)
        return
    arguments = {"confirmation_id": confirmation_id}
    try:
        result = await run_tool(tools, out, "place_order", arguments, {})
    except ToolsDown:
        # The answer was lost, so we do not know. Never claim either.
        out.say(
            "I lost the connection while placing the order, so I do not know if it went through. "
            "Please check your orders before you try again."
        )
        raise
    if result["status"] == "ok":
        order = result["order"]
        out.send("order_status", **order)
        out.send("cart", **_empty_cart(result))
        out.say(
            f"Done. Order #{order['order_id']} from {order['restaurant_name']} is placed: "
            f"₹{order['total']:,}, about {order['eta_minutes']} minutes. You can cancel it until "
            "the restaurant starts preparing it. The limits you told me in this chat, allergies "
            "too, are now cleared. Put a lasting allergy in your profile."
        )
    elif result["status"] in ASK_AGAIN:
        out.say(ASK_AGAIN[result["status"]])
        preview = await _preview(tools, out)
        if not await ask(turn, out, preview):
            out.say(f"It cannot be ordered now: {preview['message']}.")
    else:
        out.say(f"I have not placed the order: {result['message']}.")


def _empty_cart(result: dict) -> dict:
    return {
        "status": "ok",
        "message": "",
        "active_restrictions": result["active_restrictions"],
        "restaurant": None,
        "items": [],
        "total": 0,
        "eta_minutes": None,
    }
