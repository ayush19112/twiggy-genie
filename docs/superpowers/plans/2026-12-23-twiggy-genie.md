# Twiggy Genie Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Food ordering over MCP with a web agent, safe by code.

**Architecture:** One FastAPI app holds commerce logic, REST, MCP (`/mcp`) and the Genie agent; Next.js is the UI. All rules live in `policy.py` and are reached only through `commerce.py`.

**Tech Stack:** Python 3.12, uv, FastAPI, psycopg 3, `mcp` v2 pinned, pytest, Next.js, Neon, Vercel.

**Spec:** `docs/superpowers/specs/2026-12-23-twiggy-genie-design.md`

## Global Constraints

- Diets in strictness order: `jain` < `veg` < `eggetarian` < `nonveg`.
- Allergens: dairy, egg, gluten, peanut, shellfish, soy, tree_nut. Unknown values are rejected.
- ETA = max prep minutes + km / 20 km/h.
- Lifecycle seconds: PLACED 120, ACCEPTED 60, PREPARING 120, OUT_FOR_DELIVERY 180.
- Confirmation expires after 600 s. High value is above 2000.
- Restaurant `description` never leaves the database layer.
- No agent framework. Keep files small; the author must explain every line.
- No secrets in git. No work email in commits.

## Review Focus

- "non-veg" read as veg by text matching: must read as nonveg.
- "peanut chikki please" read as an allergy: must not.
- Negative or zero quantity in `add_to_cart`: rejected (0 only removes with `mode=set`).
- One user passing another user's order or confirmation id: "not found".
- Two concurrent `place_order` calls with one id: exactly one order.

---

### Task 1: Scaffold and pure rules
**Files:** `backend/pyproject.toml`, `backend/app/{__init__,models,policy,eta,lifecycle}.py`, `backend/tests/test_{policy,eta,lifecycle}.py`
**Produces:**
- `models.Dish(id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens: frozenset[str], price, prep_minutes, rating)` (frozen dataclass)
- `policy.DIETS`, `policy.ALLERGENS`
- `policy.Restrictions(diet: str, allergens: frozenset[str], max_total: int | None, max_eta: int | None)`
- `policy.blocked_reason(dish: Dish, r: Restrictions) -> str | None`
- `policy.tighten(r, *, diet=None, allergens=(), max_total=None, max_eta=None) -> Restrictions`: diet and allergens only get stricter; caps given replace the old ones; unknown diet or allergen raises `ValueError`.
- `eta.distance_km(lat1, lng1, lat2, lng2) -> float`; `eta.eta_minutes(prep_minutes: list[int], km: float) -> int` (ceil; empty list raises `ValueError`)
- `lifecycle.status_at(placed_at: datetime, now: datetime, cancelled_at: datetime | None = None, durations=(120, 60, 120, 180)) -> str`; `lifecycle.can_cancel(status) -> bool`
- [ ] Tests first: each diet against veg/egg/nonveg/jain dishes; allergen overlap; `tighten` cannot loosen; ETA `[10, 30]` at 5 km is 45; status at 0/120/180/300/480 s; cancel only PLACED, ACCEPTED.
- [ ] Run `uv run pytest` (fails), implement, run (passes), commit.

### Task 2: Text reading and meal words
**Files:** `backend/app/{constraints,meals}.py`, `backend/tests/test_{constraints,meals}.py`
**Produces:**
- `constraints.read_constraints(text: str) -> Found(max_total, max_eta, allergens: frozenset, diet)` (absent = None or empty)
- `constraints.is_yes(text: str) -> bool`: the whole message, trimmed of case and punctuation, is in {yes, yes please, confirm, confirmed, haan, ha, place it, place the order, yes place it}
- `meals.matches(query: str, dish_name: str, restaurant_name: str, cuisine: str) -> bool`; dessert/sweet = Gulab Jamun, Rasmalai, Fruit Custard, Chocolate Brownie, Peanut Chikki; lunch/dinner = not dessert; breakfast = dosas, Idli Sambar, Medu Vada, Rava Upma, Aloo Paratha, Chole Bhature
- [ ] Tests: "under ₹300 … in 30 minutes, no peanuts, I'm vegetarian" gives (300, 30, {peanut}, veg); "non-veg" gives nonveg; "egg fried rice please" gives no diet, no allergy; "peanut chikki please" no allergy; "nut allergy" gives peanut and tree_nut; "yes but make it two" is not yes.
- [ ] Red, green, commit.

### Task 3: Deploy spike (needs DATABASE_URL and Vercel)
**Files:** `vercel.json`, `backend/app/main.py`, minimal `frontend/`
- [ ] `/api/health` queries Neon; `/mcp` answers `tools/list` for one dummy tool; `/api/stream` sends 5 SSE ticks 1 s apart.
- [ ] Deploy; confirm ticks arrive one by one through the public URL. If Services fails, switch to two projects and record it.

### Task 4: Schema, seed, auth
**Files:** `backend/app/{schema.sql,db.py,seed.py,auth.py}`, `backend/tests/test_auth.py`, `data/`
**Produces:** `db.connect()`; `auth.create_user(conn, profile) -> int`; `auth.issue_token(conn, user_id) -> str`; `auth.user_for_token(conn, token) -> User | None`; `auth.create_eval_user(conn, diet, allergens, city, budget=None) -> str` (address = city centre)
- [ ] Seed gives 120 restaurants, 3000 dishes, ids unchanged; rerunning is safe.
- [ ] Tests: token round trip; only the hash is stored; unknown allergen rejected.

### Task 5: Commerce and confirmation
**Files:** `backend/app/commerce.py`, `backend/tests/test_commerce.py`
**Produces:** `search`, `menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, each `(conn, user, ...)` returning a Pydantic model; arguments as in the spec's tool table.
- [ ] Tests: closed restaurant refused; blocked dish refused; restriction said at search still blocks at add; second restaurant refused without `replace_cart`; place without, with expired, with reused, with stale-cart id all fail; concurrent place gives one order; over budget and over 2000 need a second call; another user's order is not found.

### Task 6: REST, eval token, MCP
**Files:** `backend/app/{api.py,mcp_server.py,main.py}`, `backend/tests/test_mcp.py`
- [ ] `/api/auth/signup`, `/api/auth/login`, `/api/eval/token`, profile, cart, orders.
- [ ] 8 MCP tools as thin wrappers, `TokenVerifier` auth, typed outputs.
- [ ] Tests: no token is 401; `tools/list` shows 8 tools with output schemas; full order over MCP.
- [ ] Check with MCP Inspector against the deployed URL.

### Task 7: Genie agent (needs an LLM key)
**Files:** `backend/app/genie/{llm,mcp_client,agent,routes}.py`, `backend/tests/test_agent.py`
**Produces:** `agent.run_turn(user, chat_id, text) -> AsyncIterator[Event]` with events text, tool_call, tool_result, cart, preview, order_status
- [ ] Tests with a fake LLM: `place_order` is not in the model's tool list; it runs only after a yes to a preview; other text drops the pending confirmation; above 2000 needs two yeses; code-read constraints override model arguments; step cap.

### Task 8: Web app
**Files:** `frontend/app/{signup,login,profile,chat}`, components for tool trace, cart panel, preview card
- [ ] Sign up, set profile, chat, confirm, watch status, on the live link.

### Task 9: Evals and docs
**Files:** `evals/run_evals.py`, `README.md`, `ARCHITECTURE.md`
- [ ] Pass rules from the spec; throttle and resume on 429; report success, violations, tool calls, latency, cost.
- [ ] README: live link, how to get a test token, client configs, results, limits.
