"""Database tests use TEST_DATABASE_URL only. The main database's URL is never read here."""

import os
from pathlib import Path

import pytest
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
