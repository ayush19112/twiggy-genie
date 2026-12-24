# Architecture

A guide for reading the code. The [README](README.md) has the state of the project and its known
limits.

## The one idea

The model chooses dishes. Code decides what is allowed. A wrong or tricked model can pick a bad
dish, but the cart refuses it if it breaks the user's diet or allergies, and Genie's model cannot
place an order.

## Pieces

```mermaid
flowchart LR
    B[Browser: Next.js] -->|/api, cookie| A[api.py, REST]
    B -->|/api/chats, answer streamed| G[genie/, the agent]
    G <-->|chat completions| L[Gemini or Groq]
    G -->|/mcp, the user's token| M[mcp_server.py, 8 tools]
    C[Claude, Cursor, Inspector] -->|/mcp, Bearer token| M
    A --> K[commerce.py]
    G -->|reads the cart, saves what the user said| K
    M --> K
    K --> P[policy.py, eta.py, lifecycle.py]
    K --> D[(Neon Postgres)]
```

Paths are under `backend/app/`. One Vercel project holds both services. `vercel.json` sends `/api/*`
and `/mcp` to Python and the rest to Next.js, so there is one domain and no CORS.

| File | Job |
|---|---|
| `main.py` | the FastAPI app, with the MCP app mounted in it |
| `api.py`, `auth.py` | REST routes; users, passwords, tokens |
| `mcp_server.py` | the eight tools, each a thin wrapper |
| `commerce.py` | the list of functions that REST, MCP and Genie may use; the code is in `search.py`, `cart.py`, `orders.py` |
| `policy.py`, `eta.py`, `lifecycle.py`, `meals.py` | the rules, as functions without a database |
| `constraints.py` | reads allergies, diet, limits and "yes" from a chat message |
| `genie/` | the agent: `routes.py`, `store.py`, `agent.py`, `confirm.py`, `tools.py`, `prompt.py`, `llm.py`, `mcp_client.py`, `stream.py` |

REST, MCP and Genie all go through `commerce.py`. The diet and allergen rule exists once: search, menu,
add, preview and place all call `blocked_reason` in `policy.py`. Search filters in Python for that
reason; a city has only about 500 dishes.

## One message to Genie

"Order a masala dosa, no dairy":

1. `store.open_turn`, in one transaction: lock the chat, close any open question, read the message with
   `constraints.py`, **save "no dairy" on the cart**, save the message, load the history, cart and last
   orders. It commits before Genie calls `/mcp`, because commerce locks the user's row.
2. `agent._loop`: call the model with the prompt and the tools it may use. At most 8 model calls, 5
   tool calls for each, and 50 seconds.
3. For each tool call, `tools.enforce` removes the arguments the model may not set and adds what the
   user said. Then the call goes to `/mcp` with the user's own token.
4. `tools.shrink` gives the model a short version of the result. The browser gets events as they
   happen: `tool_call`, `tool_result`, `cart`, `preview`, `order_status`, `text`, `done`.
5. A `preview_order` that needs an answer ends the turn. `confirm.ask` stores the question, then shows
   the preview. Code writes the question, not the model.
6. If the next message is a plain yes, or the Confirm button is pressed, `confirm.answer_yes` runs, with
   no model. Any other message closes the question.

The loop is written by hand, without an agent framework. A text is sent in pieces after its model call
has finished; it is not token by token from the model.

## Data model

`schema.sql`. Every table that belongs to a user has `user_id`, and the queries filter on it. Child rows
point to the parent by `(id, user_id)`, so the database itself refuses to mix two users.

| Table | Notes |
|---|---|
| `restaurants`, `dishes` | the dataset, with its own ids (`R001`, `D0001`) |
| `users`, `tokens` | scrypt for passwords; only the SHA-256 of a token is stored |
| `carts` | the limits said for this request, on top of the profile |
| `cart_items` | dish and quantity |
| `confirmations` | id, hash of the cart, total, limits, expiry; one live row for each user, by a unique index |
| `orders`, `order_items` | name and price as they were; `confirmation_id` is unique |
| `chats`, `messages` | `chats.pending` is the open question |

An order's status is not stored. `lifecycle.status_at` computes it from `placed_at`, so no background
job is needed. Only a cancellation is stored.

## Where each guardrail lives

| Rule | Where |
|---|---|
| Diet and allergens | `policy.blocked_reason`; through `cart.check_dish` at add, preview and place |
| Closed restaurant, other city | `cart.check_dish`; search leaves them out |
| Limits read from chat reach every call | `constraints.py` reads them, `cart.remember` saves them, `tools.enforce` adds them |
| Diet and allergens only get stricter | `policy.tighten`. A new price or time cap replaces the old one, also a higher one |
| They stay until an order is placed | `cart.empty_cart`, called only by `place_order`. The user can also clear them, by REST only |
| Order cap and time limit | `orders.py`, at preview and again at place |
| Above ₹2,000 | `orders._check_extra_yeses`; two questions in `genie/confirm.py`, the second only for the cart and address that were shown |
| No order without a preview | `orders.place_order` and `_valid_confirmation` |
| No order without the user's yes, in Genie | `genie/confirm.py`, `constraints.is_yes`; `place_order` is hidden in `genie/tools.py` and refused in `genie/agent.py` |
| Cancel only if the message has the word "cancel", and not "don't cancel", in Genie | `agent._asks_to_cancel` |
| Text injected in restaurant descriptions | `models.Restaurant` has no description, and the queries select only its fields. No tool returns it, so no model sees it |
| A misspelt tool argument | an error, not ignored: `mcp_server.py` |
| Another user's data | the token decides the user; no tool or route takes a user id |

## Why the confirmation id lives in code

A prompt that says "ask before you order" is a request, and a model can be talked out of it. A random id
that was never given out cannot be made up.

`preview_order` checks every rule. Only if all pass does it store a random id with a hash of the dishes,
quantities, prices and address. It is valid for 10 minutes. A new preview, a change of the cart or a new
limit voids it.

`place_order` takes only that id. In one transaction it locks the user's row, checks that the id is this
user's, unused, not expired and for the same cart, checks the rules again, and writes the order. Two
calls at once run one after the other, and the second finds the id used.

Two flags let a user go past a limit: `allow_over_budget` and `acknowledge_high_value`. Each counts only
if `preview_order` has refused this same cart for that reason before. So it has no effect on the first
call.

**The honest limit.** The server sees tool calls, not people. The model of an external MCP client can
call `preview_order` and then `place_order` without asking anyone, and it can set the two flags after
the refusal. It can also raise the cap itself, without any refusal, by sending a higher `max_total`: a cap
stated for an order replaces the profile's budget, as the spec asks, and the server cannot know who
stated it. The preview then only warns that the total is above the profile's budget. What the server
guarantees there is a fresh preview of exactly this cart, with diet, allergens, closed restaurants, city
and the caps in force checked. The tool descriptions ask for a yes, and `place_order` carries a "destructive" hint that a
client may use to ask the user. Neither is enforced. In Genie it is: its model never gets
`place_order`, the flags, the caps or the id.

## Ask or act

| Situation | Decided by |
|---|---|
| "Something nice", or "make it two" with an empty cart: ask one question | prompt (`prompt.py`) |
| A dish, cuisine, meal, taste, diet or allergy is named: search and propose | prompt |
| Only something different fits: offer it, do not add it | prompt |
| An allergy without a food we know ("I have an allergy"): ask which, before any search | code (`constraints.py`, `agent._answer`) |
| Place it? Go over the budget? Above ₹2,000, sure? | code (`confirm.py`) |
| Is this message a yes? | code: a short list of whole messages. "Sure" and "ok" are not on it |

The split: where a mistake costs one more message, the prompt decides. Where it could cost an unsafe or
unwanted order, code does. The prompt rows are what the evals have to measure, and they have not been
run with a real model yet.

## Evals

`evals/run_evals.py` talks to the app from outside, like a user. `evals/scoring.py` judges the saved
conversation, cart and orders. It reads the dataset itself, so a bug in `policy.py` cannot hide from it.

## Trade-offs

| Choice | Gain | Price |
|---|---|---|
| Genie calls its own `/mcp` over HTTP | the same path as every other client | an extra request and two database connections for each tool call |
| Limits are read with patterns | the same every time, testable, no model can drop what was read | unusual wording is missed, and sometimes it is too strict |
| A lock on the user's row in every commerce call that uses the cart or an order | no races between two calls of one user | one user's calls run one after the other |
| No connection pool in the app | simple in serverless; Neon's pooler does it | a new connection for each call, slow from far away |
| Status computed from the clock | no worker | the progress is a simulation |
| Gemini, then Groq if it fails | one provider can be down or out of quota | two models to test. After a failure it stays with the second for the rest of the turn |
| No tool can loosen a diet or an allergy | a model cannot undo one | a mistake stays until an order, or until the user clears it in the web app |
| Python and TypeScript | FastAPI and the MCP SDK on one side, Next.js on the other | two languages, and the response types are written twice |
