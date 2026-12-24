"""Database tests use TEST_DATABASE_URL only. The main database's URL is never read here."""

import os
import time
from pathlib import Path
from threading import Thread

import pytest
import uvicorn
from psycopg.conninfo import conninfo_to_dict

from app.db import connect
from app.seed import apply_schema, read_dataset, seed

NAME = "TEST_DATABASE_URL"
ENV_FILE = Path(__file__).parents[1] / ".env"


def read_test_url() -> str:
    """From the environment, or else that one line of backend/.env."""
    if NAME in os.environ:
        return os.environ[NAME]
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == NAME:
                return value.strip().strip("\"'")
    return ""


def check_is_test_database(url: str) -> None:
    # The message must not contain the URL, because it holds the password.
    if not conninfo_to_dict(url).get("dbname", "").endswith("_test"):
        raise RuntimeError(f"{NAME} must name a database ending in _test; refusing to run")


@pytest.fixture(scope="session")
def test_database():
    """Tables and dataset, committed once per run."""
    url = read_test_url()
    if not url:
        pytest.skip(f"{NAME} is not set, so database tests are skipped")
    check_is_test_database(url)
    os.environ[NAME] = url
    with connect(NAME) as conn:
        apply_schema(conn)
        seed(conn, *read_dataset())


@pytest.fixture(scope="module")
def shared_conn(test_database):
    """One connection per file, because each new one costs several slow round trips."""
    conn = connect(NAME)
    yield conn
    conn.close()


@pytest.fixture
def conn(shared_conn):
    """Whatever a test writes is rolled back."""
    yield shared_conn
    shared_conn.rollback()


@pytest.fixture(scope="session")
def server(test_database):
    """The whole app on a real local port, against the test database. Gives its URL.

    One for the run, because the MCP session manager can start only once. The requests commit,
    so the users they made are removed at the end.
    """
    from app.main import app

    with connect(NAME) as conn:
        last_id = conn.execute("SELECT coalesce(max(id), 0) AS id FROM users").fetchone()["id"]

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", os.environ[NAME])
        web = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
        thread = Thread(target=web.run)
        thread.start()
        while not web.started and thread.is_alive():
            time.sleep(0.05)
        yield f"http://127.0.0.1:{web.servers[0].sockets[0].getsockname()[1]}"
        web.should_exit = True
        thread.join()

    with connect(NAME) as conn:
        for table in (
            "messages", "chats", "order_items", "orders", "confirmations", "cart_items", "carts",
            "tokens",
        ):
            conn.execute(f"DELETE FROM {table} WHERE user_id > %s", [last_id])
        conn.execute("DELETE FROM users WHERE id > %s", [last_id])
