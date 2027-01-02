from collections.abc import Iterator
from secrets import token_hex

import pytest
from sqlalchemy import URL, Connection, create_engine, make_url
from sqlalchemy.pool import NullPool
from testcontainers.community.postgres import PostgresContainer

from datacraft.database.connection import connect_readonly


@pytest.fixture(scope="session")
def reader_password() -> str:
    return token_hex(16)


@pytest.fixture(scope="session")
def admin_url(pytestconfig: pytest.Config, reader_password: str) -> Iterator[URL]:
    root = pytestconfig.rootpath
    postgres = PostgresContainer(
        "postgres:16-alpine",
        username="postgres",
        password=token_hex(16),
        dbname="datacraft_dev",
        driver="psycopg",
    )
    postgres.with_env("DATACRAFT_DB_PASSWORD", reader_password)
    # Use the same entrypoint script and schema paths as compose.yaml.
    postgres.with_copy_into_container(
        root / "examples/schema.sql", "/opt/datacraft/schema.sql"
    )
    postgres.with_copy_into_container(
        root / "docker/postgres/init.sql",
        "/docker-entrypoint-initdb.d/01-datacraft.sql",
    )
    with postgres:
        yield make_url(postgres.get_connection_url())


@pytest.fixture(scope="session")
def shop_url(admin_url: URL, reader_password: str) -> URL:
    return admin_url.set(username="datacraft", password=reader_password)


@pytest.fixture
def connection(shop_url: URL) -> Iterator[Connection]:
    with connect_readonly(shop_url) as conn:
        yield conn
    assert conn.closed


@pytest.fixture
def admin_connection(admin_url: URL) -> Iterator[Connection]:
    # Closing the uncommitted connection rolls back test DDL and SET LOCAL ROLE.
    with create_engine(admin_url, poolclass=NullPool).connect() as conn:
        yield conn
