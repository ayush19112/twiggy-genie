"""Database connections."""

import os

import psycopg
from psycopg.rows import dict_row


def connect(variable: str = "DATABASE_URL") -> psycopg.Connection:
    """Open a connection to the database whose URL is in this environment variable.

    Use it as `with connect() as conn:`, which commits at the end, or rolls back on an
    error, and closes. There is no pool here: DATABASE_URL already points at Neon's pooler.
    """
    return psycopg.connect(
        os.environ[variable],
        row_factory=dict_row,  # rows are dicts: row["name"]
        connect_timeout=15,
        prepare_threshold=None,  # the pooler can switch servers, which loses prepared statements
    )
