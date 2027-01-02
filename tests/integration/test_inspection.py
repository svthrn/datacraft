import pytest
from sqlalchemy import (
    URL,
    CheckConstraint,
    Connection,
    Numeric,
    UniqueConstraint,
    text,
)
from sqlalchemy.exc import DataError

from datacraft.database.connection import connect_readonly
from datacraft.database.converter import to_database_schema
from datacraft.database.inspector import (
    AmbiguousForeignKeyError,
    CrossSchemaForeignKeyError,
    SchemaNotFoundError,
    inspect_schema,
)
from datacraft.schema.models import ColumnType, IdentityMode, KeySchema

pytestmark = pytest.mark.integration


def test_reader_uses_one_read_only_snapshot(connection: Connection) -> None:
    identity = connection.execute(text("SELECT current_database(), current_user")).one()
    assert identity == ("datacraft_dev", "datacraft")
    assert connection.scalar(text("SHOW transaction_read_only")) == "on"
    assert connection.scalar(text("SHOW transaction_isolation")) == "repeatable read"


def test_reader_can_select_but_not_modify_shop_tables(connection: Connection) -> None:
    query = text("""
        SELECT relname,
               has_table_privilege(oid, 'SELECT'),
               has_table_privilege(oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
        FROM pg_catalog.pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
    """)
    privileges = connection.execute(query).all()
    assert privileges
    for table, can_read, can_write in privileges:
        assert can_read, table
        assert not can_write, table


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


def test_convert_shop_schema_after_disconnect(shop_url: URL) -> None:
    with connect_readonly(shop_url) as connection:
        metadata = inspect_schema(connection)

    assert connection.closed
    schema = to_database_schema(metadata)
    assert schema.name == "public"
    assert [t.name for t in schema.tables] == [
        "order_items",
        "orders",
        "products",
        "users",
    ]
    users = schema.table("users")
    assert users.primary_key == KeySchema(("id",), "users_pkey")
    assert users.column("id").identity is IdentityMode.ALWAYS
    assert users.column("email").length == 254
    assert users.column("phone").nullable
    assert users.column("created_at").data_type is ColumnType.TIMESTAMPTZ
    assert users.column("created_at").default == "CURRENT_TIMESTAMP"
    assert users.unique_constraints == (KeySchema(("email",), "users_email_key"),)

    products = schema.table("products")
    price = products.column("price")
    assert (price.data_type, price.precision, price.scale) == (
        ColumnType.NUMERIC,
        10,
        2,
    )
    assert products.check_constraints[0].name == "products_price_positive"
    assert "price" in products.check_constraints[0].expression

    items = schema.table("order_items")
    assert [i.name for i in items.indexes] == [
        "order_items_order_id_idx",
        "order_items_product_id_idx",
    ]
    assert [
        (fk.columns, fk.referenced_table, fk.referenced_columns)
        for fk in items.foreign_keys
    ] == [(("order_id",), "orders", ("id",)), (("product_id",), "products", ("id",))]


def test_reflect_nulls_not_distinct_for_constraints_and_indexes(
    admin_connection: Connection,
) -> None:
    conn = admin_connection
    conn.exec_driver_sql("""
        CREATE TABLE public.contacts (
            email text, phone text, alias text, handle text,
            CONSTRAINT email_key UNIQUE NULLS NOT DISTINCT (email),
            CONSTRAINT alias_key UNIQUE (alias)
        )
    """)
    conn.exec_driver_sql("""
        CREATE UNIQUE INDEX phone_key ON public.contacts (phone) NULLS NOT DISTINCT
    """)
    conn.exec_driver_sql("CREATE UNIQUE INDEX handle_key ON public.contacts (handle)")
    conn.exec_driver_sql("GRANT SELECT ON public.contacts TO datacraft")
    conn.exec_driver_sql("SET LOCAL ROLE datacraft")

    contacts = to_database_schema(inspect_schema(conn)).table("contacts")
    assert {k.name: k.nulls_not_distinct for k in contacts.unique_constraints} == {
        "email_key": True,
        "alias_key": False,
    }
    assert {i.name: i.nulls_not_distinct for i in contacts.indexes} == {
        "phone_key": True,
        "handle_key": False,
    }


def test_invalid_and_absent_schemas(connection: Connection) -> None:
    with pytest.raises(ValueError, match="schema name"):
        inspect_schema(connection, "  ")
    with pytest.raises(SchemaNotFoundError, match="missing_schema"):
        inspect_schema(connection, "missing_schema")


def test_existing_empty_schema_returns_no_tables(admin_connection: Connection) -> None:
    admin_connection.exec_driver_sql("CREATE SCHEMA empty_shop")
    admin_connection.exec_driver_sql("GRANT USAGE ON SCHEMA empty_shop TO datacraft")
    admin_connection.exec_driver_sql("SET LOCAL ROLE datacraft")

    assert not inspect_schema(admin_connection, "empty_shop").tables


def test_inspection_ignores_views(admin_connection: Connection) -> None:
    admin_connection.exec_driver_sql(
        "CREATE VIEW public.user_emails AS SELECT email FROM public.users"
    )
    admin_connection.exec_driver_sql("GRANT SELECT ON public.user_emails TO datacraft")
    admin_connection.exec_driver_sql("SET LOCAL ROLE datacraft")

    tables = inspect_schema(admin_connection).tables
    assert "public.users" in tables
    assert "public.user_emails" not in tables


def test_cross_schema_fk_cannot_bind_to_a_local_namesake(
    admin_connection: Connection,
) -> None:
    conn = admin_connection
    conn.exec_driver_sql("CREATE SCHEMA datacraft_fk_test")
    conn.exec_driver_sql("CREATE TABLE datacraft_fk_test.users (id bigint PRIMARY KEY)")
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


@pytest.mark.parametrize("namesake", [False, True], ids=["alone", "with-namesake"])
def test_dotted_fk_target_column_is_rejected_before_reflection(
    admin_connection: Connection, namesake: bool
) -> None:
    conn = admin_connection
    conn.exec_driver_sql('CREATE TABLE public.parent ("ext.id" integer PRIMARY KEY)')
    if namesake:
        conn.exec_driver_sql(
            'CREATE TABLE public."parent.ext" (id integer PRIMARY KEY)'
        )
    conn.exec_driver_sql("""
        CREATE TABLE public.child (
            pid integer CONSTRAINT child_fk REFERENCES public.parent ("ext.id")
        )
    """)
    conn.exec_driver_sql("SET LOCAL ROLE datacraft")

    with pytest.raises(AmbiguousForeignKeyError) as error:
        inspect_schema(conn)
    message = str(error.value)
    assert "child_fk" in message
    assert "public.child" in message
    assert "public.parent" in message
    assert "'ext.id'" in message


def test_dotted_table_and_source_column_remain_supported(
    admin_connection: Connection,
) -> None:
    conn = admin_connection
    conn.exec_driver_sql('CREATE TABLE public."parent.ext" (id integer PRIMARY KEY)')
    conn.exec_driver_sql("""
        CREATE TABLE public.child (
            "parent.id" integer REFERENCES public."parent.ext" (id)
        )
    """)
    conn.exec_driver_sql("SET LOCAL ROLE datacraft")

    child = to_database_schema(inspect_schema(conn)).table("child")
    (key,) = child.foreign_keys
    assert key.columns == ("parent.id",)
    assert key.referenced_table == "parent.ext"
    assert key.referenced_columns == ("id",)


def test_query_failure_is_not_a_connection_failure(shop_url: URL) -> None:
    with pytest.raises(DataError), connect_readonly(shop_url) as connection:
        connection.execute(text("SELECT 1 / 0"))
    assert connection.closed
