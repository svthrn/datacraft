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


def assert_rejected_before_connect(value: str | URL) -> None:
    with patch(
        "psycopg.connect", side_effect=SQLAlchemyError("unexpected I/O")
    ) as driver:
        with pytest.raises(DatabaseConnectionError) as error, connect_readonly(value):
            pytest.fail("An invalid URL must not yield a connection")
        driver.assert_not_called()
    assert "private-password" not in "".join(traceback.format_exception(error.value))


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
    assert_rejected_before_connect(value)


@pytest.mark.parametrize(
    "value",
    [
        "postgresql://localhost/demo?dbname=other_db",
        "postgresql://localhost/demo?dbname=demo&dbname=demo",
        "postgresql://localhost/demo?dbname=demo&dbname=other_db",
        "postgresql://localhost/demo?dbname=&dbname=demo",
        URL.create("postgresql", database="demo", query={"dbname": "other_db"}),
    ],
)
def test_ambiguous_database_never_reaches_driver(value: str | URL) -> None:
    assert_rejected_before_connect(value)


def test_matching_database_keeps_other_options() -> None:
    engine = create_inspection_engine(
        "postgresql://localhost/demo?dbname=demo&sslmode=require&connect_timeout=8"
    )
    try:
        assert engine.url.database == "demo"
        assert "dbname" not in engine.url.query
        assert engine.url.query["sslmode"] == "require"
        assert engine.url.query["connect_timeout"] == "8"
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "value",
    [
        "postgresql://localhost:0/demo",
        "postgresql://localhost:-1/demo",
        "postgresql://localhost:65536/demo",
        "postgresql://localhost:5_432/demo",
        "postgresql://localhost:+123/demo",
        "postgresql://localhost/demo?port=0",
        "postgresql://localhost/demo?port=-1",
        "postgresql://localhost/demo?port=65536",
        "postgresql://localhost/demo?port=bad",
        "postgresql://localhost/demo?port=",
        pytest.param("postgresql://localhost/demo?port=" + "9" * 5000, id="oversized"),
        "postgresql://localhost/demo?port=5432&port=5433",
        "postgresql:///demo?host=localhost:0",
        "postgresql:///demo?host=first:5432&host=second:0",
        "postgresql:///demo?host=first,second&port=5432,65536",
        URL.create("postgresql", database="demo", port=0),
        URL.create("postgresql", database="demo", query={"port": "bad"}),
    ],
)
def test_invalid_port_never_reaches_driver(value: str | URL) -> None:
    assert_rejected_before_connect(value)


@pytest.mark.parametrize("port", [1, 65535])
@pytest.mark.parametrize(
    "template",
    ["postgresql://localhost:{}/demo", "postgresql://localhost/demo?port={}"],
)
def test_port_boundaries_reach_dialect(template: str, port: int) -> None:
    engine = create_inspection_engine(template.format(port))
    try:
        _, options = engine.dialect.create_connect_args(engine.url)
        assert int(options["port"]) == port
    finally:
        engine.dispose()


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
