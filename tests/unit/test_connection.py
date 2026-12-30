import traceback
from unittest.mock import patch

import pytest
from sqlalchemy import URL, Engine
from sqlalchemy.exc import SQLAlchemyError

from datacraft.database.connection import (
    DatabaseConnectionError,
    connect_readonly,
    create_inspection_engine,
)


@pytest.mark.parametrize("scheme", ["postgresql", "postgresql+psycopg"])
def test_engine_is_lazy_and_uses_psycopg(scheme: str) -> None:
    with patch("psycopg.connect") as driver_connect:
        engine = create_inspection_engine(f"{scheme}://localhost/example")
        try:
            driver_connect.assert_not_called()
            assert engine.url.drivername == "postgresql+psycopg"
            assert engine.url.query["connect_timeout"] == "5"
            assert engine.hide_parameters
        finally:
            engine.dispose()


def test_url_preserves_special_characters_and_explicit_timeout() -> None:
    url = URL.create(
        "postgresql",
        username="reader",
        password="a:b@c/d?#",
        database="example",
        query={"connect_timeout": "12", "sslmode": "require"},
    )
    engine = create_inspection_engine(url)
    try:
        assert engine.url == url.set(drivername="postgresql+psycopg")
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "value",
    [
        "",
        "not-a-url",
        "sqlite:///example",
        "postgresql+asyncpg://localhost/example",
        "postgresql://localhost/",
        "postgresql://user:private-password@localhost:bad-port/example",
    ],
)
def test_invalid_url_fails_before_connection(value: str) -> None:
    with patch.object(Engine, "connect") as connect:
        with pytest.raises(DatabaseConnectionError) as error:
            create_inspection_engine(value)
        connect.assert_not_called()
    assert "private-password" not in "".join(traceback.format_exception(error.value))


def test_failed_connection_disposes_pool_and_hides_driver_message() -> None:
    failure = SQLAlchemyError("private-password")
    with (
        patch.object(Engine, "connect", side_effect=failure),
        patch.object(Engine, "dispose") as dispose,
        pytest.raises(DatabaseConnectionError) as error,
        connect_readonly("postgresql://localhost/example"),
    ):
        pytest.fail("An unavailable database must not yield a connection")

    dispose.assert_called_once()
    assert "private-password" not in "".join(traceback.format_exception(error.value))
