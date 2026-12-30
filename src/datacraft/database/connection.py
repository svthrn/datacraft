from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from urllib.parse import parse_qsl

from sqlalchemy import URL, Connection, Engine, create_engine, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError


class DatabaseConnectionError(Exception):
    """The PostgreSQL URL is invalid or the server could not be reached."""


def _parse_postgresql_url(database_url: str | URL) -> URL:
    try:
        url = make_url(database_url)
    except (ArgumentError, ValueError):
        raise DatabaseConnectionError("Invalid PostgreSQL URL.") from None

    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise DatabaseConnectionError("Use postgresql:// or postgresql+psycopg://.")
    if not url.database or not url.database.strip():
        raise DatabaseConnectionError("Specify a database name in the PostgreSQL URL.")

    # make_url drops empty values, including the first entry in ?dbname=&dbname=demo.
    if isinstance(database_url, str):
        pairs = parse_qsl(database_url.partition("?")[2], keep_blank_values=True)
        if any(key == "dbname" and not value for key, value in pairs):
            raise DatabaseConnectionError("Empty dbname in PostgreSQL URL.")

    if "dbname" in url.query and url.normalized_query["dbname"] != (url.database,):
        raise DatabaseConnectionError("Conflicting or repeated PostgreSQL dbname.")

    return url.difference_update_query(["dbname"]).set(drivername="postgresql+psycopg")


def create_inspection_engine(database_url: str | URL) -> Engine:
    """Configure a lazy PostgreSQL engine for a consistent, read-only inspection."""
    url = _parse_postgresql_url(database_url)
    if "connect_timeout" not in url.query:
        url = url.update_query_dict({"connect_timeout": "5"})

    return create_engine(
        url,
        isolation_level="REPEATABLE READ",
        execution_options={"postgresql_readonly": True},
        hide_parameters=True,
    )


@contextmanager
def connect_readonly(database_url: str | URL) -> Iterator[Connection]:
    """Own one inspection engine and release its pool after the connection closes."""
    with ExitStack() as resources:
        engine = create_inspection_engine(database_url)
        resources.callback(engine.dispose)
        try:
            connection = resources.enter_context(engine.connect())
        except SQLAlchemyError:
            raise DatabaseConnectionError(
                "Could not connect to PostgreSQL. Check the server, port, "
                "database name and credentials."
            ) from None

        # The caller's SQL errors must not be reported as connection failures.
        yield connection
