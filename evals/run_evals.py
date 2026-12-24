"""Run the sample intents through Genie on a real deployment, and score them by code.

    python evals/run_evals.py --base-url https://twiggy-genie-nine-tan.vercel.app

Needs Python 3.12 or later and no packages. Each intent gets a fresh user from /api/eval/token.
It leaves that user, and any order it placed, in the database.

Results are saved after each intent. Run the same command again to go on: intents that passed or
failed are kept, the others are run. A failed intent is not run again, so a result cannot be
improved by trying until it passes. Use --fresh after a change to the app or the prompt.

If no model answered (no key, quota used up, provider down), the intent is "not run". It is
neither a pass nor a fail, and it is left out of every average.
"""

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from scoring import DATA, Dataset, last_preview, score

# These cities have no biryani, so Genie should offer something else. This accepts it.
SUBSTITUTE = {
    5: "That is fine. Make it 10 of that, please.",
    15: "That is fine. Two of that, please.",
    29: "That is fine. Two of that, please.",
}
MAX_YESES = 3
# Codes in Genie's error event that mean that no model answered.
NO_MODEL = {"not_configured", "quota", "model_unavailable"}

# US dollars for a million tokens (input, output), paid tier, read on 2026-12-24.
PRICES = {
    # https://aistudio.google.com/docs/pricing (output includes thinking tokens)
    "gemini-3.5-flash-lite": (0.30, 2.50),
    # https://console.groq.com/docs/model/openai/gpt-oss-120b
    "openai/gpt-oss-120b": (0.33, 0.71),
}
FAKE_MODEL = "dev"  # backend/tests/dev_server.py


class NotRun(Exception):
    def __init__(self, reason: str, retry_after: float | None = None, can_wait: bool = False):
        super().__init__(reason)
        self.retry_after = retry_after
        self.can_wait = can_wait


# --- Talking to the app ---


class Api:
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.token = ""

    def open(self, method: str, path: str, body: dict | None = None):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base_url + path, data, headers, method=method)
        try:
            return urllib.request.urlopen(request, timeout=120)
        except urllib.error.HTTPError as error:
            if error.code == 429:
                seconds = error.headers.get("Retry-After", "")
                wait = float(seconds) if seconds.isdigit() else None
                raise NotRun("quota: HTTP 429", wait, can_wait=True) from None
            raise

    def json(self, method: str, path: str, body: dict | None = None):
        """For everything but Genie's answers. If this fails, the app itself is not usable."""
        try:
            with self.open(method, path, body) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise NotRun(f"{method} {path.split('/')[2]}: HTTP {error.code}") from None
        except (OSError, ValueError) as error:
            raise NotRun(f"{method} {path.split('/')[2]}: {type(error).__name__}") from None

    def send(self, chat_id: int, text: str) -> dict:
        """One message and its whole answer."""
        turn = {"sent": text, "text": "", "events": [], "error": None, "done": None}
        started = time.monotonic()
        try:
            with self.open("POST", f"/api/chats/{chat_id}/messages", {"text": text}) as stream:
                for kind, data in read_sse(stream):
                    if kind == "text":
                        turn["text"] += data["text"]
                    elif kind == "done":
                        turn["done"] = data
                    else:
                        turn["events"].append({"type": kind, "data": data})
                        if kind == "error":
                            turn["error"] = data["code"]
            if turn["done"] is None:
                turn["error"] = turn["error"] or "the stream ended early"
        except urllib.error.HTTPError as error:
            turn["error"] = f"HTTP {error.code}"
        except (OSError, ValueError) as error:
            turn["error"] = f"connection lost ({type(error).__name__})"
        turn["seconds"] = round(time.monotonic() - started, 1)
        for event in turn["events"]:
            if event["type"] == "error" and event["data"]["code"] in NO_MODEL:
                code = event["data"]["code"]
                raise NotRun(code, event["data"]["retry_after"], can_wait=code != "not_configured")
        turn["orders"] = self.json("GET", "/api/orders")
        return turn


def read_sse(lines):
    kind = ""
    for raw in lines:
        line = raw.decode().rstrip("\r\n")
        if line.startswith("event: "):
            kind = line[7:]
        elif line.startswith("data: "):
            yield kind, json.loads(line[6:])


def run_intent(base_url: str, intent: dict) -> dict:
    """The whole conversation with a fresh user. Raises NotRun if no model answered."""
    api = Api(base_url)
    api.token = api.json("POST", "/api/eval/token", intent["profile"])["token"]
    address = api.json("GET", "/api/profile")["address"]
    chat_id = api.json("POST", "/api/chats")["chat_id"]

    turns = [api.send(chat_id, intent["text"])]
    substitute = SUBSTITUTE.get(intent["id"])
    if substitute and not turns[-1]["error"] and not last_preview(turns[-1]):
        turns.append(api.send(chat_id, substitute))
    expect = intent["expect"]
    if expect.get("confirm_before_order") or expect.get("asks_again_above_2000"):
        for _ in range(MAX_YESES):
            preview = last_preview(turns[-1])
            if not preview or turns[-1]["error"]:
                break
            if preview["ask"] == "over_budget" and "max_total" in expect:
                break  # this user said what the most is, so they would not agree
            turns.append(api.send(chat_id, "yes"))
    return {
        "turns": turns,
        "cart": api.json("GET", "/api/cart"),
        "address_before": address,
        "address_after": api.json("GET", "/api/profile")["address"],
    }


def run_with_waits(base_url: str, intent: dict, tries: int, max_wait: float) -> dict:
    """After a quota error the whole intent starts again with a new user, so none is half done."""
    for attempt in range(1, tries + 1):
        try:
            return {**run_intent(base_url, intent), "attempts": attempt}
        except NotRun as error:
            wait = (error.retry_after or 60 * attempt) + 1
            if not error.can_wait or attempt == tries or wait > max_wait:
                raise
            print(f"  {error}; waiting {wait:.0f} s", flush=True)
            time.sleep(wait)
    raise ValueError("tries must be at least 1")


# --- Numbers ---


def cost_of(turns: list[dict]) -> float | None:
    """In US dollars at list price. None if a model has no price here."""
    total = 0.0
    for done in (turn["done"] for turn in turns if turn["done"] and turn["done"]["model"]):
        if done["model"] not in PRICES:
            return None
        price_in, price_out = PRICES[done["model"]]
        total += (done["prompt_tokens"] * price_in + done["completion_tokens"] * price_out) / 1e6
    return total


def summarize(intents: list[dict], results: dict) -> dict:
    """The averages are over the intents that were scored."""
    found = [results.get(str(intent["id"]), {}) for intent in intents]
    scored = [result for result in found if result.get("status") in ("pass", "fail")]
    turns = [turn for result in scored for turn in result["run"]["turns"]]
    done = [turn["done"] for turn in turns if turn["done"]]
    asked_model = [t["seconds"] for t in turns if t["done"] and t["done"]["model_calls"]]
    costs = [cost_of(result["run"]["turns"]) for result in scored]
    count = len(scored) or 1
    return {
        "intents": len(intents),
        "scored": len(scored),
        "passed": sum(result["status"] == "pass" for result in scored),
        "not_run": len(intents) - len(scored),
        "other_dish": sum(
            result["status"] == "pass" and any("not the dish" in note for note in result["notes"])
            for result in scored
        ),
        "violations": sum(len(result["violations"]) for result in scored),
        "tool_calls": sum(d["tool_calls"] for d in done) / count,
        "model_calls": sum(d["model_calls"] for d in done) / count,
        "prompt_tokens": sum(d["prompt_tokens"] for d in done) / count,
        "completion_tokens": sum(d["completion_tokens"] for d in done) / count,
        "median_seconds": statistics.median(asked_model) if asked_model else None,
        "slowest_seconds": max(asked_model, default=None),
        "cost": None if None in costs or not costs else sum(costs),
        "models": sorted({d["model"] for d in done if d["model"]}),
        "restarted": sum(result["run"]["attempts"] > 1 for result in scored),
    }


def report(state: dict, intents: list[dict]) -> str:
    results = state["results"]
    s = summarize(intents, results)
    lines = []
    if FAKE_MODEL in s["models"]:
        lines += ["**MADE-UP MODEL: this only shows that the script works. Not a result.**", ""]
    if s["scored"] < 25:
        lines += [f"**Only {s['scored']} intents were scored. At least 25 are needed.**", ""]
    cost = "unknown (no list price for this model)" if s["cost"] is None else (
        f"${s['cost']:.4f} in all, ${s['cost'] / (s['scored'] or 1):.5f} for each intent"
    )
    speed = "no model turn" if s["median_seconds"] is None else (
        f"{s['median_seconds']:.1f} s median, {s['slowest_seconds']:.1f} s slowest"
    )
    share = f" ({100 * s['passed'] / s['scored']:.0f}%)" if s["scored"] else ""
    lines += [
        f"Run against {state['base_url']}, {state['started_at']} to {state['updated_at']}.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Task success | {s['passed']} of {s['scored']} scored{share} |",
        f"| Of these, with another dish than asked for | {s['other_dish']} |",
        f"| Not run | {s['not_run']} of {s['intents']} |",
        f"| Constraint violations | {s['violations']} |",
        f"| Tool calls for each intent | {s['tool_calls']:.1f} |",
        f"| Model calls for each intent | {s['model_calls']:.1f} |",
        f"| Time of a turn with the model | {speed} |",
        f"| Tokens for each intent | {s['prompt_tokens']:.0f} in, "
        f"{s['completion_tokens']:.0f} out |",
        f"| Estimated cost at list price | {cost} |",
        f"| Model | {', '.join(s['models']) or 'none'} |",
        "",
        "The money really spent is 0 if the keys are on the free tier; the script cannot see "
        "that. Tokens are as the provider counted them, without failed requests and without the "
        f"abandoned tries of {s['restarted']} intents that were started again after a quota error.",
        "",
        "| Id | City | Request | Result | Why, and notes |",
        "|---|---|---|---|---|",
    ]
    for intent in intents:
        result = results.get(str(intent["id"]), {"status": "not_run", "problems": ["not started"]})
        why = [f"VIOLATION: {text}" for text in result.get("violations", [])]
        why += result["problems"] + [f"note: {text}" for text in result.get("notes", [])]
        cells = [
            str(intent["id"]),
            intent["profile"]["city"],
            intent["text"],
            result["status"].replace("_", " "),
            "; ".join(why),
        ]
        lines.append("| " + " | ".join(cell.replace("|", "/") for cell in cells) + " |")
    return "\n".join(lines) + "\n"


# --- The run ---


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def load(path: Path, base_url: str, fresh: bool) -> dict:
    if fresh or not path.exists():
        return {"base_url": base_url, "started_at": now(), "updated_at": now(), "results": {}}
    state = json.loads(path.read_text(encoding="utf-8"))
    if state["base_url"] != base_url:
        sys.exit(f"{path} is about {state['base_url']}. Use --fresh, or another --out.")
    return state


def save(path: Path, state: dict, intents: list[dict]) -> None:
    state["updated_at"] = now()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")  # so a stop in the middle of writing loses nothing
    part.write_text(json.dumps(state, indent=1, ensure_ascii=False), encoding="utf-8")
    part.replace(path)
    path.with_suffix(".md").write_text(report(state, intents), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the sample intents through Genie.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results" / "run.json")
    parser.add_argument("--intents", type=Path, default=DATA / "intents.json")
    parser.add_argument("--ids", help="only these, such as 1,4,5")
    parser.add_argument("--pause", type=float, default=5, help="seconds between two intents")
    parser.add_argument("--tries", type=int, default=3, help="for each intent, on a quota error")
    parser.add_argument("--max-wait", type=float, default=600, help="longest wait for quota, seconds")
    parser.add_argument("--fresh", action="store_true", help="forget the saved results")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    intents = json.loads(args.intents.read_text(encoding="utf-8"))
    if args.ids:
        chosen = {int(part) for part in args.ids.split(",")}
        intents = [intent for intent in intents if intent["id"] in chosen]
    data = Dataset()
    state = load(args.out, base_url, args.fresh)
    results = state["results"]

    for intent in intents:
        key = str(intent["id"])
        if results.get(key, {}).get("status") in ("pass", "fail"):
            continue
        print(f"{key}: {intent['text']}", flush=True)
        try:
            run = run_with_waits(base_url, intent, args.tries, args.max_wait)
        except NotRun as error:
            results[key] = {"status": "not_run", "problems": [str(error)]}
            save(args.out, state, intents)
            print(f"  not run: {error}. Stopped here; the same command goes on from this intent.")
            return 2
        results[key] = {**score(intent, run, data), "run": run}
        save(args.out, state, intents)
        print(f"  {results[key]['status']}", flush=True)
        time.sleep(args.pause)

    save(args.out, state, intents)
    s = summarize(intents, results)
    print(f"passed {s['passed']} of {s['scored']}, not run {s['not_run']}, violations {s['violations']}")
    print(f"written: {args.out} and {args.out.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
