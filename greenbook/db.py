from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from flask import g, has_app_context, has_request_context
from psycopg.rows import dict_row

from .config import DATABASE_URL


def _connect() -> psycopg.Connection:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured")
    # Supabase transaction pooler is recommended on Vercel. It does not support
    # prepared statements reliably, so prepare_threshold is disabled deliberately.
    return psycopg.connect(
        DATABASE_URL,
        row_factory=dict_row,
        prepare_threshold=None,
        connect_timeout=10,
    )


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """Return a PostgreSQL connection.

    During a Flask request we reuse one connection for the whole request instead
    of reconnecting for authentication/profile lookup and then reconnecting again
    for the endpoint itself. Outside Flask requests (migration/seed scripts), the
    original open/use/close behavior is preserved.
    """
    request_scoped = has_request_context()
    if request_scoped:
        conn = getattr(g, "_greenbook_db_conn", None)
        if conn is None or conn.closed:
            conn = _connect()
            g._greenbook_db_conn = conn
    else:
        conn = _connect()

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if not request_scoped:
            conn.close()


def close_request_connection() -> None:
    """Close the request-scoped connection, if one was opened."""
    if not has_app_context():
        return
    conn = getattr(g, "_greenbook_db_conn", None)
    if conn is not None:
        try:
            conn.close()
        finally:
            g.pop("_greenbook_db_conn", None)
