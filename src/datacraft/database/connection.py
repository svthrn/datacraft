from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import URL, Connection, Engine, create_engine, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError


class DatabaseConnectionError(Exception):
    """The PostgreSQL URL is invalid or the server could not be reached."""


def _validate_ports(port: int | None, url: URL) -> None:
    # A zero port can disappear when the dialect builds its driver arguments.
    ports = [str(port)] if port is not None else []
    for value in url.normalized_query.get("port", ()):
        ports.extend(value.split(","))

    # SQLAlchemy also accepts repeated ?host=name:port parameters.
    for host in url.normalized_query.get("host", ()):
        if host.count(":") == 1 and not host.startswith("/"):
            ports.append(host.rsplit(":", 1)[1])

    for token in ports:
        if not token.isascii() or not token.isdecimal() or not 1 <= int(token) <= 65535:
            raise DatabaseConnectionError(
                "PostgreSQL ports must be between 1 and 65535."
            )


def _parse_postgresql_url(database_url: str | URL) -> URL:
    try:
        url = make_url(database_url)
        # SQLAlchemy accepts Python integer syntax (e.g. 5_432) and drops
        # blank query values. Check the original spelling for string inputs.
        if isinstance(database_url, str):
            parts = urlsplit(database_url, allow_fragments=False)
            for key, value in parse_qsl(parts.query, keep_blank_values=True):
                if key in {"dbname", "port"} and not value:
                    raise DatabaseConnectionError(f"Empty {key} in PostgreSQL URL.")
            port = parts.port
        else:
            port = url.port
        _validate_ports(port, url)
    except (ArgumentError, ValueError):
        raise DatabaseConnectionError("Invalid PostgreSQL URL.") from None

    if url.drivername not in {"postgresql", "postgresql+psycopg"}:
        raise DatabaseConnectionError("Use postgresql:// or postgresql+psycopg://.")
    if not url.database or not url.database.strip():
        raise DatabaseConnectionError("Specify a database name in the PostgreSQL URL.")

    if "dbname" in url.query and url.normalized_query["dbname"] != (url.database,):
        raise DatabaseConnectionError("Conflicting or repeated PostgreSQL dbname.")

    return url.difference_update_query(["dbname"]).set(drivername="postgresql+psycopg")


def create_inspection_engine(database_url: str | URL) -> Engine:
    """Configure a lazy PostgreSQL engine for a consistent, read-only inspection."""
    url = _parse_postgresql_url(database_url)
    if "connect_timeout" not in url.query:
        url = url.update_query_dict({"connect_timeout": "5"})

    try:
        return create_engine(
            url,
            isolation_level="REPEATABLE READ",
            execution_options={"postgresql_readonly": True},
            hide_parameters=True,
        )
    except (ArgumentError, ValueError):
        # The dialect validates combinations of host and port parameters here.
        raise DatabaseConnectionError(
            "Invalid PostgreSQL connection options."
        ) from None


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
