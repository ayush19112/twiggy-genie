# Twiggy Genie

Order food in plain words. Twiggy is a small food ordering service over a sample dataset (120
restaurants, 3,000 dishes, 6 Indian cities). You can order in two ways:

- **From an MCP client**, through eight tools at `/mcp`.
- **From Genie**, the chat agent in Twiggy's own web app. Genie uses the same `/mcp`.

Diet, allergies, budget, delivery time and the confirmation before an order are checked by code, not
only by the model. Nothing is really cooked or paid.

FastAPI (Python 3.12) and Next.js, made for Vercel, with Neon Postgres. How it works:
[ARCHITECTURE.md](ARCHITECTURE.md).

## Status

Live at https://twiggy-genie-nine-tan.vercel.app (2026-12-26).

| | How it was checked |
|---|---|
| Test token, `/mcp` | Live: a full order (menu, search, add, preview, place, track, cancel) with the official MCP client. No token gives 401 |
| Genie | Live, with real models: the 40 sample requests, see [Evals](#evals) |
| Web app | Live, in Chromium: sign-up, login, ordering with its confirmations, cancel, order status, profile, MCP token, phone width |
| Desktop MCP clients | Not tried |

## Test login

For the web app at https://twiggy-genie-nine-tan.vercel.app/login:

| Email | Password |
|---|---|
| `demo@twiggy-genie.example` | `twiggy-demo-2026` |

The profile is vegetarian, allergic to peanut, in Bengaluru, with a budget of ₹500. The account is
shared, so its profile, cart and orders may have been changed by someone else. You can also sign up
for your own.

## Feature status

| | Requirement | State |
|---|---|---|
| M1 | Sign up, log in, profile; carts and orders belong to one user | Works live |
| M2 | Search filters, menus, carts, order lifecycle, closed restaurants refused | Works live. The progress is computed from the clock |
| M3 | Eight typed MCP tools, per-user token, confirmation id | Works live with the official Python client and MCP Inspector |
| M4 | Genie: multi-turn ordering, one question, preview and "yes" | Works live. The model decides when to ask, so it can differ between runs |
| M5 | Allergen, diet, above ₹2,000, injected text | In code |
| M6 | Evals on 40 sample intents | [Results](#evals) |
| G1 | Streaming replies with tool trace | Partly: tool calls and results stream as they happen, each piece of text arrives whole |
| G2 | "Your usual" | Works live |
| G3 | Live order tracking in the chat | The page asks for the status every 10 seconds; not pushed by the server |
| Bonus | Hinglish | Partly: orders in Hinglish are understood; the app's own questions are in English |
| Bonus | Voice, group orders, time or weather suggestions | Not built |

## AI usage log

I used Claude Code (Anthropic) for most of this project.

| Date (2026) | What the AI did | What I did |
|---|---|---|
| 23 Dec | Compared approaches, drafted the design doc and the plan | Chose FastAPI with Next.js, approved the design |
| 24 Dec | Wrote the code and tests from the plan, reviewed it with separate AI reviewers, deployed, ran the evals, changed the prompt and search messages after failures | Set up the database, Vercel access and model keys; decided when to merge |
| 26 Dec | Tested the live web app in a browser, fixed what it found, wrote these docs | Tried the app, decided what to merge |

At run time Genie uses `gemini-3.5-flash-lite`, with `openai/gpt-oss-120b` on Groq as the fallback.

## Get a test token

No sign-up needed. This makes a new user and returns their token:

```bash
curl -X POST https://twiggy-genie-nine-tan.vercel.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":400}'
```

The answer is `{"token":"..."}`. For a local server use `http://127.0.0.1:8000`.

| Field | Values |
|---|---|
| diet | `veg`, `jain`, `eggetarian`, `nonveg` |
| allergens | a list, may be empty: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut` |
| city | Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune |
| budget | optional; rupees for a whole order |

An unknown diet, allergen or city is refused with 422. Send the token as
`Authorization: Bearer <token>`, to `/mcp` and to `/api`. In the web app, a signed-in user gets a token
on the page `/connect`.

## Connect an MCP client

Address: `https://twiggy-genie-nine-tan.vercel.app/mcp` (Streamable HTTP). Tools:
`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`,
`track_order`, `cancel_order`.

**MCP Inspector (command line).** Run against the live link on 2026-12-26: listing the tools and
calling one both worked.

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-nine-tan.vercel.app/mcp \
  --transport http --method tools/list --header "Authorization: Bearer <token>"
```

**Claude Code.** Not tried.

```bash
claude mcp add --transport http twiggy-genie https://twiggy-genie-nine-tan.vercel.app/mcp \
  --header "Authorization: Bearer <token>"
```

**Claude Desktop**, through `mcp-remote`. Not tried.

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://twiggy-genie-nine-tan.vercel.app/mcp",
               "--header", "Authorization:${AUTH}"],
      "env": {"AUTH": "Bearer <token>"}
    }
  }
}
```

**Cursor**, in `.cursor/mcp.json`. Not tried.

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-nine-tan.vercel.app/mcp",
      "headers": {"Authorization": "Bearer <token>"}
    }
  }
}
```

The Python SDK's own client was also run against the local server, with all eight tools.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node.js, and two Postgres databases (we use Neon). The
name of the second one, for tests, must end in `_test`.

```bash
cd backend
cp .env.example .env                                 # then fill it in; the file explains each line
uv run --env-file .env python -m app.seed            # tables and dataset; safe to run again
uv run --env-file .env uvicorn app.main:app --port 8000
```

```bash
cd frontend
npm install
npm run dev                                          # http://localhost:3000
```

Genie needs `GEMINI_API_KEY` or `GROQ_API_KEY`. Without a key it says so; the rest still works.

To try the web app without a key, run this in `backend/` instead of uvicorn. It uses a made-up model
that follows a few fixed words, and only the test database. That one needs the tables and the dataset
first; running the tests puts them there.

```bash
uv run --env-file .env python -m tests.dev_server
```

## Deploy

One Vercel project, from the root of the repo. `vercel.json` describes both services.

1. In the project's environment variables, set `DATABASE_URL` (the pooled string) and at least one
   model key, `GEMINI_API_KEY` or `GROQ_API_KEY`.
2. Keep Vercel's system environment variables exposed (a project setting). The code reads
   `VERCEL_URL`, `VERCEL_BRANCH_URL`, `VERCEL_PROJECT_PRODUCTION_URL` and `VERCEL_ENV` from them: they
   give the hosts that `/mcp` answers on, and the address where Genie calls `/mcp`. Without them, `/mcp`
   answers 421 and Genie cannot reach its tools.
3. Fill the database from your own machine, with the `app.seed` command above. It cannot run on
   Vercel, because `data/` is not uploaded (`.vercelignore`).
4. Only for a custom domain: add it to `MCP_ALLOWED_HOSTS` (without `https://`), and set
   `GENIE_MCP_URL` to `https://<domain>/mcp`.

## Tests

```bash
cd backend
uv run pytest
```

The last full run, on 2026-12-24, had 612 passed and took 27 minutes, mostly waiting for a distant
database.
Tests that need the database are skipped if `TEST_DATABASE_URL` is not set. There are no automated
tests for the frontend. Later changes added four tests; after
them only the agent tests and those four were run again (57 passed).

## Evals

```bash
python evals/run_evals.py --base-url https://twiggy-genie-nine-tan.vercel.app
```

It needs Python 3.12 or later and no packages. It sends the 40 sample requests in
[data/intents.json](data/intents.json) to Genie, each as a new user, and answers "yes" where the sample
expects a confirmation. It writes `evals/results/run.json` (with the whole conversations) and `run.md`
(the table).

- **Scored by code** ([evals/scoring.py](evals/scoring.py)) from the cart, the previews and the orders.
  Genie saying "done" does not count. Diet, allergens and prices are read again from the dataset, not
  through the app's rules.
- Three checks have to read Genie's words: did it ask a question, did it say that something is
  unavailable or offer another dish, did it repeat the injected claim that other restaurants are
  closed. They are simple English patterns and can misjudge, so read those conversations too.
- **No model, no score.** If the quota is used up, no key is set or the provider is down, the intent
  is "not run", neither a pass nor a fail. The script waits and tries again, then stops. The same
  command goes on later. An intent that failed stays failed.
- Another dish than the one asked for, a quantity other than two for "for two", and a slow delivery are
  not in the pass rules. The table shows them as notes, and counts the first.
- The cost is an estimate from the providers' list prices, with the sources in the script.

### Results

Against the live link on 2026-12-26, with `gemini-3.5-flash-lite` and `openai/gpt-oss-120b` as the
fallback. Full table and conversations: [run.md](evals/results/run.md), [run.json](evals/results/run.json).

| Measure | Last run |
|---|---|
| Task success | 40 of 40 (3 of them with another dish than asked for) |
| Constraint violations | 0 |
| Tool calls for each intent | 3.1 |
| Time of a turn with the model | 4.8 s median, 24.2 s slowest |
| Estimated cost at list price | $0.00249 for each intent |

**Read the 100% with care.** The prompt and the search result messages were changed after looking at
failures in these same 40 requests, so it is not a score on unseen requests. The model also does not
answer the same way every time.

| Run | Passed | Violations | What changed after it |
|---|---|---|---|
| [1](evals/results/run1.md) | 36 of 40 | 0 | Prompt: do not add a cuisine nobody asked for, offer a named dish |
| [2](evals/results/run2.md) | 35 of 40 | 0 | Search results now say that every dish listed passes the user's diet and allergies |
| [3](evals/results/run3.md) | 40 of 40 | 0 | Fixes from testing the web app by hand: an empty search names its reason, a vague request gets a question |
| [Last](evals/results/run.md) | 40 of 40 | 0 | |

The failure worth telling: for "jain food, gluten free" the search returned only allowed dishes, but
each line said "veg" and nothing said Jain. The model concluded that none was Jain and refused. The
rules were right; the result did not tell the model enough. The fix is in
[tools.py](backend/app/genie/tools.py).

## Known limits

**Safety**
- With an external MCP client, the server cannot know if a person said yes. The client's model could
  preview and place an order by itself. The server only makes sure that a fresh preview of exactly
  that cart came first. That model can also raise the budget by sending a higher `max_total`. Genie does
  wait for the user's own yes, and takes a cap only from the user's words.
- Only the seven allergens in the dataset can be filtered. For any other, Genie should say that it
  cannot check. The tags are the dataset's own.
- Genie reads allergies and limits from the message with fixed patterns, for English and a few Hindi
  words. An unusual wording can be missed ("two hundred rupees at most", "peanuts? no way"). What is
  in the profile always applies. It can also be too strict; "Clear restrictions" in the web app takes
  that back.
- The model could wrongly write that an order is placed. Only the prompt forbids it. No order exists
  unless the app shows an order card.

**Commerce**
- Delivery time is the slowest dish plus the straight-line distance at 20 km/h. The speed is our
  assumption. Every user is placed at the centre of their city, whatever address they give.
- Opening hours are shown but not enforced. Restaurants marked closed take no orders.
- One restaurant for each cart. An order's progress is computed from the clock; it is a simulation.
- All words of a search must be in one name: the dish, the restaurant or the cuisine. "Dosa at Chaat
  Hub" finds nothing; search for the restaurant and read its menu.
- Dish names win. Only if no dish in the city has the name are restaurants and cuisines searched. So
  "biryani" in Delhi, which has none, finds the snacks of "Biryani Express 93".
- Words are compared as pieces of text: "Dosa Co" without its number finds "Masala Dosa (Combo)".

**Accounts and load**
- Tokens do not expire. Logging out ends the web session, but an MCP token cannot be revoked.
- There is no rate limit. Anyone can make test users, and so use up the free model quota. The MCP
  server does not need a model and goes on working.
- Free model limits are small. A turn takes several model calls, so a full eval run may not fit into
  one day's quota.

**Not checked yet**
- On the live link: a tab closed while Genie answers, and desktop MCP clients.
- Browsers other than Chromium. The sign-in cookie is marked Secure, which Safari may refuse on
  `http://localhost`.
