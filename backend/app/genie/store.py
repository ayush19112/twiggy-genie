"""The chat in Postgres. A function on Vercel keeps nothing between two messages.

Each function here is one short transaction that has ended before Genie calls /mcp: commerce
locks the user's row, so holding it while waiting for /mcp would wait forever.
"""

import secrets
from dataclasses import asdict, dataclass, field

import psycopg
from psycopg.types.json import Jsonb

from app import commerce
from app.constraints import is_yes, read_constraints
from app.db import connect
from app.models import User
from app.policy import Restrictions

HISTORY_MESSAGES = 8  # how many the model sees
LAST_ORDERS = 3


@dataclass(frozen=True)
class Pending:
    """A question Genie's code has asked. Only the user's very next message can answer it."""

    ask: str  # allergy, over_budget, first_yes, high_value or place
    confirmation_id: str | None = None  # only for "place"
    agreed_over_budget: bool = False
    items: list = field(default_factory=list)  # what the user saw
    pending_id: str = field(default_factory=lambda: secrets.token_urlsafe(9))


@dataclass
class Turn:
    """One user message and all that is needed to answer it."""

    user_id: int
    city: str
    chat_id: int
    token: str
    text: str
    said_yes_to: Pending | None  # the question this message says yes to
    ask_which_allergy: bool
    new_unfiltered_allergy: bool  # said in this message
    unfiltered_allergy: bool  # said at any time in this chat
    asked: Restrictions
    cart: dict  # a CartResult
    orders: list[dict]
    history: list[dict]  # role and content, oldest first, without this message
    dishes_seen: list[str]


class NotOpen(Exception):
    """The button belongs to a question that is no longer waiting."""


# --- Chats ---


def new_chat(conn: psycopg.Connection, user: User) -> int:
    return conn.execute("INSERT INTO chats (user_id) VALUES (%s) RETURNING id", [user.id]).fetchone()[
        "id"
    ]


def list_chats(conn: psycopg.Connection, user: User) -> list[dict]:
    return conn.execute(
        """SELECT id AS chat_id, created_at FROM chats
           WHERE user_id = %s ORDER BY id DESC LIMIT 20""",
        [user.id],
    ).fetchall()


def read_chat(conn: psycopg.Connection, user: User, chat_id: int) -> dict | None:
    """For the browser: every message with its events, and the open question."""
    chat = _chat(conn, user, chat_id)
    if chat is None:
        return None
    messages = [
        {
            "role": row["role"],
            "text": row["content"]["text"],
            "events": row["content"].get("events", []),
            "created_at": row["created_at"],
        }
        for row in _messages(conn, user, chat_id)
    ]
    pending = chat["pending"]
    return {
        "chat_id": chat_id,
        "messages": messages,
        "pending": pending and {"pending_id": pending["pending_id"], "ask": pending["ask"]},
    }


def _chat(conn: psycopg.Connection, user: User, chat_id: int, lock: str = "") -> dict | None:
    return conn.execute(
        f"SELECT pending FROM chats WHERE id = %s::numeric AND user_id = %s {lock}",
        [chat_id, user.id],
    ).fetchone()


def _messages(conn: psycopg.Connection, user: User, chat_id: int) -> list[dict]:
    return conn.execute(
        """SELECT role, content, created_at FROM messages
           WHERE chat_id = %s AND user_id = %s ORDER BY id""",
        [chat_id, user.id],
    ).fetchall()


# --- One turn ---


def open_turn(
    conn: psycopg.Connection,
    user: User,
    token: str,
    chat_id: int,
    text: str,
    pending_id: str | None = None,
) -> Turn | None:
    """Save the message and what it asks for, and load the rest. None: no such chat.

    pending_id is given when the user pressed Confirm on that question.
    """
    # Locked, so two messages at once cannot both answer the same question.
    chat = _chat(conn, user, chat_id, lock="FOR UPDATE")
    if chat is None:
        return None
    pending = Pending(**chat["pending"]) if chat["pending"] else None
    if pending_id is not None:
        if pending is None or pending.pending_id != pending_id or pending.ask == "allergy":
            raise NotOpen
    # Answered or not, the question is closed now.
    _write_pending(conn, user.id, chat_id, None)

    about_allergy = pending is not None and pending.ask == "allergy"
    yes = pending is not None and not about_allergy and (pending_id is not None or is_yes(text))

    # "peanuts" as the answer to "allergic to what?" means "allergic to peanuts".
    found = read_constraints(f"allergic to {text}" if about_allergy else text)
    cart, asked = commerce.remember(
        conn,
        user,
        diet=found.diet,
        allergens=found.allergens,
        max_total=found.max_total,
        max_eta=found.max_eta,
    )
    # Asked once. If the answer is still no food we know, we say that we cannot filter it.
    unfiltered = found.unclear_allergy and about_allergy

    earlier = _messages(conn, user, chat_id)
    _insert(conn, user.id, chat_id, "user", {"text": text, "unfiltered_allergy": unfiltered})
    seen = [row["content"]["dishes"] for row in earlier if row["content"].get("dishes")]
    return Turn(
        user_id=user.id,
        city=user.city,
        chat_id=chat_id,
        token=token,
        text=text,
        said_yes_to=pending if yes else None,
        ask_which_allergy=found.unclear_allergy and not about_allergy,
        new_unfiltered_allergy=unfiltered,
        unfiltered_allergy=unfiltered
        or any(row["content"].get("unfiltered_allergy") for row in earlier),
        asked=asked,
        cart=cart.model_dump(mode="json"),
        orders=[
            order.model_dump(mode="json")
            for order in commerce.list_orders(conn, user)[:LAST_ORDERS]
        ],
        history=[
            {"role": row["role"], "content": row["content"]["text"]}
            for row in earlier[-HISTORY_MESSAGES:]
            if row["content"]["text"]
        ],
        dishes_seen=seen[-1] if seen else [],
    )


def save_pending(turn: Turn, pending: Pending) -> None:
    """Called before the question is shown, so a fast yes always finds it."""
    with connect() as conn:
        _write_pending(conn, turn.user_id, turn.chat_id, pending)


def save_answer(turn: Turn, text: str, events: list[dict], dishes: list[str]) -> None:
    content = {"text": text, "events": events, "dishes": dishes}
    with connect() as conn:
        _insert(conn, turn.user_id, turn.chat_id, "assistant", content)


def _write_pending(
    conn: psycopg.Connection, user_id: int, chat_id: int, pending: Pending | None
) -> None:
    # The id also has its own column: a foreign key there makes sure it is this user's.
    conn.execute(
        """UPDATE chats SET pending = %s, pending_confirmation_id = %s
           WHERE id = %s AND user_id = %s""",
        [
            Jsonb(asdict(pending)) if pending else None,
            pending.confirmation_id if pending else None,
            chat_id,
            user_id,
        ],
    )


def _insert(
    conn: psycopg.Connection, user_id: int, chat_id: int, role: str, content: dict
) -> None:
    conn.execute(
        "INSERT INTO messages (chat_id, user_id, role, content) VALUES (%s, %s, %s, %s)",
        [chat_id, user_id, role, Jsonb(content)],
    )
