from dataclasses import FrozenInstanceError

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from datacraft.database.converter import UnsupportedSchemaError, to_database_schema
from datacraft.schema.models import (
    CheckConstraintSchema,
    ColumnSchema,
    ColumnType,
    DatabaseSchema,
    ForeignKeySchema,
    IdentityMode,
    IndexSchema,
    KeySchema,
    TableSchema,
)


def test_schema_can_be_built_without_database_objects() -> None:
    column = ColumnSchema("name", ColumnType.VARCHAR, nullable=False, length=120)
    schema = DatabaseSchema("shop", tables=(TableSchema("users", columns=(column,)),))

    assert schema.table("users").column("name") == column
    with pytest.raises(KeyError, match="orders"):
        schema.table("orders")
    with pytest.raises(KeyError, match="phone"):
        schema.table("users").column("phone")
    for field in ("length", "name"):
        with pytest.raises(FrozenInstanceError):
            setattr(column, field, None)


def test_empty_schema_keeps_its_name() -> None:
    assert to_database_schema(sa.MetaData(schema="shop")) == DatabaseSchema("shop")


@pytest.mark.parametrize(
    "mode", [None, False, True], ids=["default", "distinct", "not-distinct"]
)
def test_unique_nulls_not_distinct_option(mode: bool | None) -> None:
    metadata = sa.MetaData(schema="shop")
    users = sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.Text),
        sa.Column("phone", sa.Text),
        sa.UniqueConstraint("email", postgresql_nulls_not_distinct=mode),
    )
    sa.Index("by_phone", users.c.phone, unique=True, postgresql_nulls_not_distinct=mode)

    table = to_database_schema(metadata).table("users")
    assert table.unique_constraints[0].nulls_not_distinct is (mode is True)
    assert table.indexes[0].nulls_not_distinct is (mode is True)
    assert table.primary_key == KeySchema(("id",))


def test_conversion_detaches_the_schema_and_preserves_column_order() -> None:
    metadata = sa.MetaData(schema="shop")
    orders = sa.Table(
        "orders",
        metadata,
        sa.Column("id", sa.BigInteger, sa.Identity(always=False), primary_key=True),
        sa.Column(
            "buyer", sa.Integer, sa.ForeignKey("shop.accounts.id", name="buyer_fk")
        ),
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column(
            "created", sa.DateTime(timezone=True), server_default=sa.text("now()")
        ),
        sa.CheckConstraint("amount > 0", name="positive_amount"),
        sa.UniqueConstraint("amount", name="unique_amount"),
    )
    sa.Index("by_buyer", orders.c.buyer)
    sa.Table("accounts", metadata, sa.Column("id", sa.Integer, primary_key=True))
    schema = to_database_schema(metadata)
    metadata.clear()

    assert tuple(t.name for t in schema.tables) == ("accounts", "orders")
    table = schema.table("orders")
    assert tuple(c.name for c in table.columns) == ("id", "buyer", "amount", "created")
    assert table.primary_key == KeySchema(columns=("id",))
    assert table.column("id").identity is IdentityMode.BY_DEFAULT
    assert table.column("id").default is None
    assert table.column("buyer").nullable
    assert table.column("amount") == ColumnSchema(
        "amount", ColumnType.NUMERIC, nullable=False, precision=10, scale=2
    )
    assert table.column("created").default == "now()"
    assert table.foreign_keys == (
        ForeignKeySchema(
            columns=("buyer",),
            referenced_table="accounts",
            referenced_columns=("id",),
            name="buyer_fk",
        ),
    )
    assert table.check_constraints == (
        CheckConstraintSchema("amount > 0", "positive_amount"),
    )
    assert table.unique_constraints == (KeySchema(("amount",), "unique_amount"),)
    assert table.indexes == (IndexSchema("by_buyer", ("buyer",), unique=False),)


@pytest.mark.parametrize(
    ("sql_type", "expected"),
    [
        (sa.SMALLINT(), ColumnType.SMALLINT),
        (sa.INTEGER(), ColumnType.INTEGER),
        (sa.BIGINT(), ColumnType.BIGINT),
        (sa.VARCHAR(40), ColumnType.VARCHAR),
        (sa.TEXT(), ColumnType.TEXT),
        (sa.BOOLEAN(), ColumnType.BOOLEAN),
        (sa.NUMERIC(8, 0), ColumnType.NUMERIC),
        (sa.DATE(), ColumnType.DATE),
        (pg.TIMESTAMP(), ColumnType.TIMESTAMP),
        (pg.TIMESTAMP(timezone=True), ColumnType.TIMESTAMPTZ),
        (pg.UUID(), ColumnType.UUID),
    ],
)
def test_postgresql_types(
    sql_type: sa.types.TypeEngine[object], expected: ColumnType
) -> None:
    metadata = sa.MetaData(schema="public")
    sa.Table("sample", metadata, sa.Column("value", sql_type))
    column = to_database_schema(metadata).table("sample").column("value")
    assert column.data_type is expected


@pytest.mark.parametrize(
    "sql_type", [sa.Float(), pg.ENUM("yes", "no", name="answer"), pg.JSONB()]
)
def test_unsupported_type_reports_the_column(
    sql_type: sa.types.TypeEngine[object],
) -> None:
    metadata = sa.MetaData(schema="public")
    sa.Table("sample", metadata, sa.Column("value", sql_type))
    with pytest.raises(UnsupportedSchemaError, match=r"public\.sample\.value"):
        to_database_schema(metadata)


def test_mixed_schemas_are_rejected_before_shortening_names() -> None:
    metadata = sa.MetaData(schema="shop")
    sa.Table("users", metadata, sa.Column("id", sa.Integer))
    sa.Table("users", metadata, sa.Column("id", sa.Integer), schema="other")
    with pytest.raises(UnsupportedSchemaError, match="other.users"):
        to_database_schema(metadata)


def test_default_generated_expression_and_identity_stay_distinct() -> None:
    metadata = sa.MetaData(schema="shop")
    sa.Table(
        "invoices",
        metadata,
        sa.Column("id", sa.Integer, sa.Identity(always=True)),
        sa.Column("label", sa.String(40), server_default="customer's bill"),
        sa.Column("price", sa.Numeric(8, 0)),
        sa.Column("total", sa.Numeric(8, 0), sa.Computed("price * 2")),
        sa.Column("created", pg.TIMESTAMP(precision=3, timezone=True)),
    )
    table = to_database_schema(metadata).table("invoices")
    assert table.primary_key is None
    assert table.column("id").identity is IdentityMode.ALWAYS
    assert table.column("label").default == "'customer''s bill'"
    assert table.column("price").scale == 0
    assert table.column("total").computed == "price * 2"
    assert table.column("total").default is None
    assert table.column("created").precision == 3


def test_composite_key_column_pairs_are_preserved_for_diagnostics() -> None:
    metadata = sa.MetaData(schema="shop")
    sa.Table(
        "products",
        metadata,
        sa.Column("sku", sa.Integer),
        sa.Column("region", sa.Integer),
        sa.PrimaryKeyConstraint("region", "sku", name="regional_product"),
    )
    sa.Table(
        "items",
        metadata,
        sa.Column("code", sa.Integer),
        sa.Column("market", sa.Integer),
        sa.ForeignKeyConstraint(
            ["market", "code"],
            ["shop.products.region", "shop.products.sku"],
            name="item_product",
        ),
        sa.UniqueConstraint("market", "code", name="unique_item"),
    )
    schema = to_database_schema(metadata)
    assert schema.table("products").primary_key == KeySchema(
        ("region", "sku"), "regional_product"
    )
    items = schema.table("items")
    assert items.foreign_keys == (
        ForeignKeySchema(
            ("market", "code"), "products", ("region", "sku"), "item_product"
        ),
    )
    assert items.unique_constraints == (KeySchema(("market", "code"), "unique_item"),)


def test_unresolved_target_names_the_constraint_and_source() -> None:
    metadata = sa.MetaData(schema="shop")
    sa.Table(
        "orders",
        metadata,
        sa.Column(
            "user_id", sa.Integer, sa.ForeignKey("shop.missing.id", name="buyer")
        ),
    )
    with pytest.raises(UnsupportedSchemaError, match="buyer.*shop.orders"):
        to_database_schema(metadata)


def test_direct_reference_to_external_table_cannot_bind_to_a_namesake() -> None:
    shop = sa.MetaData(schema="shop")
    archive = sa.MetaData(schema="archive")
    users = sa.Table("users", archive, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("users", shop, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table(
        "orders",
        shop,
        sa.Column(
            "user_id", sa.Integer, sa.ForeignKey(users.c.id, name="external_user")
        ),
    )
    with pytest.raises(
        UnsupportedSchemaError, match="external_user.*shop.orders.*archive.users"
    ):
        to_database_schema(shop)


@pytest.mark.parametrize("remote_column", ["absent", "code"])
def test_composite_fk_rejects_an_external_second_column(remote_column: str) -> None:
    shop = sa.MetaData(schema="shop")
    local = sa.Table(
        "users", shop, sa.Column("id", sa.Integer), sa.Column("code", sa.Integer)
    )
    external = sa.Table(
        "users", sa.MetaData(schema="shop"), sa.Column(remote_column, sa.Integer)
    )
    sa.Table(
        "orders",
        shop,
        sa.Column("account", sa.Integer),
        sa.Column("sku", sa.Integer),
        sa.ForeignKeyConstraint(
            ["account", "sku"],
            [local.c.id, external.c[remote_column]],
            name="buyer_pair",
        ),
    )

    with pytest.raises(UnsupportedSchemaError) as error:
        to_database_schema(shop)
    message = str(error.value)
    assert "buyer_pair" in message
    assert "shop.orders" in message
    assert "shop.users" in message
    assert remote_column in message


def test_column_and_table_checks_are_both_preserved_in_stable_order() -> None:
    metadata = sa.MetaData(schema="shop")
    sa.Table(
        "products",
        metadata,
        sa.Column(
            "amount", sa.Integer, sa.CheckConstraint("amount > 0", name="positive")
        ),
        sa.CheckConstraint("amount < 100", name="limit"),
    )
    assert to_database_schema(metadata).table("products").check_constraints == (
        CheckConstraintSchema("amount < 100", "limit"),
        CheckConstraintSchema("amount > 0", "positive"),
    )


@pytest.mark.parametrize("partial", [True, False], ids=["partial", "expression"])
def test_complex_index_cannot_be_mistaken_for_a_unique_column(partial: bool) -> None:
    metadata = sa.MetaData(schema="shop")
    users = sa.Table("users", metadata, sa.Column("email", sa.Text))
    if partial:
        sa.Index(
            "by_email", users.c.email, unique=True, postgresql_where=users.c.email != ""
        )
    else:
        sa.Index("by_email", sa.func.lower(users.c.email), unique=True)
    with pytest.raises(UnsupportedSchemaError, match="by_email.*shop.users"):
        to_database_schema(metadata)
