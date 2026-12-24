"""The chat in Postgres. A function on Vercel keeps nothing between two messages.

Each function here is one short transaction that has ended before Genie calls /mcp: commerce
locks the user's row, so holding it while waiting for /mcp would wait forever.
"""

import secrets
from dataclasses import asdict, dataclass, field, replace

import psycopg
from psycopg.types.json import Jsonb

from app import commerce
from app.constraints import is_yes, read_allergy_answer, read_constraints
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
    address: str = ""  # and where it would go
    message_id: int = 0  # the user message it came from; a newer one closes the question
    pending_id: str = field(default_factory=lambda: secrets.token_urlsafe(9))


@dataclass
class Turn:
    """One user message and all that is needed to answer it."""

    user_id: int
    city: str
    chat_id: int
    message_id: int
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
    chat = _chat(conn, user.id, chat_id)
    if chat is None:
        return None
    messages = [
        {
            "role": row["role"],
            "text": row["content"]["text"],
            "events": row["content"].get("events", []),
            "created_at": row["created_at"],
        }
        for row in _messages(conn, user.id, chat_id)
    ]
    pending = chat["pending"]
    return {
        "chat_id": chat_id,
        "messages": messages,
        "pending": pending and {"pending_id": pending["pending_id"], "ask": pending["ask"]},
    }


def _chat(conn: psycopg.Connection, user_id: int, chat_id: int, lock: str = "") -> dict | None:
    return conn.execute(
        f"SELECT pending FROM chats WHERE id = %s::numeric AND user_id = %s {lock}",
        [chat_id, user_id],
    ).fetchone()


def _messages(conn: psycopg.Connection, user_id: int, chat_id: int) -> list[dict]:
    return conn.execute(
        """SELECT id, role, content, created_at FROM messages
           WHERE chat_id = %s AND user_id = %s ORDER BY id""",
        [chat_id, user_id],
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
    chat = _chat(conn, user.id, chat_id, lock="FOR UPDATE")
    if chat is None:
        return None
    earlier = _messages(conn, user.id, chat_id)
    pending = Pending(**chat["pending"]) if chat["pending"] else None
    last_said = max((row["id"] for row in earlier if row["role"] == "user"), default=0)
    if pending and pending.message_id != last_said:  # the user has written something since
        pending = None
    if pending_id is not None:
        if pending is None or pending.pending_id != pending_id or pending.ask == "allergy":
            raise NotOpen
    about_allergy = pending is not None and pending.ask == "allergy"
    yes = pending is not None and not about_allergy and (pending_id is not None or is_yes(text))

    now = commerce.view_cart(conn, user)
    dishes = [item.name for item in now.items]
    if about_allergy:
        found = read_allergy_answer(text, dishes)
    else:
        found = read_constraints(text, dishes, bool(now.active_restrictions.allergens))
    cart, asked = commerce.remember(
        conn,
        user,
        diet=found.diet,
        allergens=found.allergens,
        max_total=found.max_total,
        max_eta=found.max_eta,
    )
    # Asked once. If the answer is still no food we know, we say that we cannot filter it.
    ask_which = found.unclear_allergy and not about_allergy
    unfiltered = found.unclear_allergy and about_allergy

    # A food we do not know is remembered even if the answer is then "none of those".
    content = {"text": text, "unfiltered_allergy": unfiltered or found.unknown_food}
    message_id = _insert(conn, user.id, chat_id, "user", content)
    # The old question is closed, answered or not. The allergy question is opened here, with the
    # message, so that even a very fast answer to it is read as one.
    question = Pending(ask="allergy", message_id=message_id) if ask_which else None
    _write_pending(conn, user.id, chat_id, question)
    seen = [row["content"]["dishes"] for row in earlier if row["content"].get("dishes")]
    return Turn(
        user_id=user.id,
        city=user.city,
        chat_id=chat_id,
        message_id=message_id,
        token=token,
        text=text,
        said_yes_to=pending if yes else None,
        ask_which_allergy=ask_which,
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


def save_pending(turn: Turn, pending: Pending) -> bool:
    """Called before the question is shown, so a fast yes always finds it.

    False, and nothing is saved, if the user has written something newer: a later "yes" would
    be an answer to that, not to this question.
    """
    with connect() as conn:
        # First lock, then look. As one statement it could miss a message that was being saved
        # while it waited for the lock.
        _chat(conn, turn.user_id, turn.chat_id, lock="FOR UPDATE")
        if _newer_messages(conn, turn):
            return False
        pending = replace(pending, message_id=turn.message_id)
        _write_pending(conn, turn.user_id, turn.chat_id, pending)
    return True


def still_yes(turn: Turn) -> bool:
    """False if the user has written anything but another yes since this yes."""
    with connect() as conn:
        return all(is_yes(text) for text in _newer_messages(conn, turn))


def _newer_messages(conn: psycopg.Connection, turn: Turn) -> list[str]:
    rows = conn.execute(
        """SELECT content FROM messages
           WHERE chat_id = %s AND user_id = %s AND role = 'user' AND id > %s""",
        [turn.chat_id, turn.user_id, turn.message_id],
    ).fetchall()
    return [row["content"]["text"] for row in rows]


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
) -> int:
    return conn.execute(
        """INSERT INTO messages (chat_id, user_id, role, content)
           VALUES (%s, %s, %s, %s) RETURNING id""",
        [chat_id, user_id, role, Jsonb(content)],
    ).fetchone()["id"]
