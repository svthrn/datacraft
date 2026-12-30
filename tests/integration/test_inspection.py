import os
from collections.abc import Iterator

import pytest
from sqlalchemy import (
    URL,
    CheckConstraint,
    Connection,
    Numeric,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.exc import DataError
from sqlalchemy.pool import NullPool

from datacraft.database.connection import connect_readonly
from datacraft.database.inspector import (
    CrossSchemaForeignKeyError,
    SchemaNotFoundError,
    inspect_schema,
)


@pytest.fixture
def shop_url() -> URL:
    password = os.environ.get("DATACRAFT_DB_PASSWORD")
    if not password:
        pytest.skip("Run with uv run --env-file .env pytest tests/integration")
    return URL.create(
        "postgresql+psycopg",
        username="datacraft",
        password=password,
        host="127.0.0.1",
        port=int(os.environ.get("DATACRAFT_DB_PORT", "55432")),
        database="datacraft_dev",
    )


@pytest.fixture
def connection(shop_url: URL) -> Iterator[Connection]:
    with connect_readonly(shop_url) as conn:
        yield conn
    assert conn.closed


def test_reader_uses_one_read_only_snapshot(connection: Connection) -> None:
    identity = connection.execute(text("SELECT current_database(), current_user")).one()
    assert identity == ("datacraft_dev", "datacraft")
    assert connection.scalar(text("SHOW transaction_read_only")) == "on"
    assert connection.scalar(text("SHOW transaction_isolation")) == "repeatable read"


def test_reflect_shop_schema(connection: Connection) -> None:
    tables = inspect_schema(connection).tables
    assert set(tables) == {
        "public.users",
        "public.products",
        "public.orders",
        "public.order_items",
    }
    for table in tables.values():
        assert table.primary_key.columns.keys() == ["id"]
        assert table.c.id.identity is not None

    users = tables["public.users"]
    assert users.c.phone.nullable
    assert not users.c.email.nullable
    assert users.c.created_at.server_default is not None
    assert any(
        isinstance(key, UniqueConstraint) and key.columns.keys() == ["email"]
        for key in users.constraints
    )

    price = tables["public.products"].c.price.type
    assert isinstance(price, Numeric)
    assert (price.precision, price.scale) == (10, 2)
    assert {
        key.name
        for table in tables.values()
        for key in table.constraints
        if isinstance(key, CheckConstraint)
    } == {"products_price_positive", "order_items_quantity_positive"}

    orders = tables["public.orders"]
    items = tables["public.order_items"]
    assert orders.c.user_id.references(users.c.id)
    assert items.c.order_id.references(orders.c.id)
    assert items.c.product_id.references(tables["public.products"].c.id)
    assert {index.name for index in items.indexes} == {
        "order_items_order_id_idx",
        "order_items_product_id_idx",
    }


def test_invalid_and_absent_schemas(connection: Connection) -> None:
    with pytest.raises(ValueError, match="schema name"):
        inspect_schema(connection, "  ")
    with pytest.raises(SchemaNotFoundError, match="missing_schema"):
        inspect_schema(connection, "missing_schema")


def test_cross_schema_fk_cannot_bind_to_a_local_namesake(shop_url: URL) -> None:
    password = os.environ.get("DATACRAFT_ADMIN_PASSWORD")
    if not password:
        pytest.skip("The two-schema fixture needs the local Compose admin password")

    admin_url = shop_url.set(username="postgres", password=password)
    # Closing this uncommitted connection rolls back the entire fixture, including DDL.
    with create_engine(admin_url, poolclass=NullPool).connect() as conn:
        conn.exec_driver_sql("CREATE SCHEMA datacraft_fk_test")
        conn.exec_driver_sql(
            "CREATE TABLE datacraft_fk_test.users (id bigint PRIMARY KEY)"
        )
        conn.exec_driver_sql("""
            CREATE TABLE datacraft_fk_test.orders (
                user_id bigint CONSTRAINT fk_external_user REFERENCES public.users(id)
            )
        """)
        conn.exec_driver_sql("GRANT USAGE ON SCHEMA datacraft_fk_test TO datacraft")
        conn.exec_driver_sql(
            "GRANT SELECT ON ALL TABLES IN SCHEMA datacraft_fk_test TO datacraft"
        )
        conn.exec_driver_sql("SET LOCAL ROLE datacraft")

        # Incoming references do not add dependencies to public.
        assert "public.users" in inspect_schema(conn, "public").tables
        with pytest.raises(CrossSchemaForeignKeyError) as error:
            inspect_schema(conn, "datacraft_fk_test")
        message = str(error.value)
        assert "fk_external_user" in message
        assert "datacraft_fk_test.orders" in message
        assert "public.users" in message


def test_query_failure_is_not_a_connection_failure(shop_url: URL) -> None:
    with pytest.raises(DataError), connect_readonly(shop_url) as connection:
        connection.execute(text("SELECT 1 / 0"))
    assert connection.closed
