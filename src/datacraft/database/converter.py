"""Convert reflected PostgreSQL metadata without querying the database."""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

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


class UnsupportedSchemaError(ValueError):
    """The metadata cannot be represented faithfully by the schema models."""


def _sql(expression: sa.ClauseElement) -> str:
    # Keep reflected PostgreSQL text verbatim, including colons and percent signs.
    if isinstance(expression, sa.TextClause):
        return expression.text
    return str(
        expression.compile(
            compile_kwargs={"literal_binds": True, "include_table": False},
        )
    )


def _column_type(column: sa.Column[Any]) -> ColumnType:
    kind = column.type
    # SmallInteger and BigInteger both inherit from Integer.
    if isinstance(kind, sa.SmallInteger):
        return ColumnType.SMALLINT
    if isinstance(kind, sa.BigInteger):
        return ColumnType.BIGINT
    if isinstance(kind, sa.Integer):
        return ColumnType.INTEGER
    # Enum inherits from String and Float from Numeric. Neither is an MVP type.
    if type(kind) in (sa.String, sa.VARCHAR):
        return ColumnType.VARCHAR
    if type(kind) in (sa.Text, sa.TEXT):
        return ColumnType.TEXT
    if type(kind) in (sa.Numeric, sa.NUMERIC, sa.DECIMAL):
        return ColumnType.NUMERIC
    if isinstance(kind, sa.Boolean):
        return ColumnType.BOOLEAN
    if isinstance(kind, sa.DateTime):
        return ColumnType.TIMESTAMPTZ if kind.timezone else ColumnType.TIMESTAMP
    if isinstance(kind, sa.Date):
        return ColumnType.DATE
    if isinstance(kind, sa.Uuid):
        return ColumnType.UUID
    raise UnsupportedSchemaError(
        f"Unsupported type {kind!r} on {column.table.fullname}.{column.name}."
    )


def _column(column: sa.Column[Any]) -> ColumnSchema:
    data_type = _column_type(column)
    kind = column.type
    if column.nullable is None:
        raise UnsupportedSchemaError(
            f"Unknown nullability on {column.table.fullname}.{column.name}."
        )
    default = None
    if isinstance(column.server_default, sa.DefaultClause):
        arg = column.server_default.arg
        default = _sql(sa.literal(arg) if isinstance(arg, str) else arg)
    identity = None
    if column.identity is not None:
        identity = (
            IdentityMode.ALWAYS if column.identity.always else IdentityMode.BY_DEFAULT
        )
    return ColumnSchema(
        name=str(column.name),
        data_type=data_type,
        nullable=column.nullable,
        length=kind.length if isinstance(kind, sa.String) else None,
        precision=kind.precision
        if isinstance(kind, (sa.Numeric, pg.TIMESTAMP))
        else None,
        scale=kind.scale if isinstance(kind, sa.Numeric) else None,
        default=default,
        identity=identity,
        computed=_sql(column.computed.sqltext) if column.computed is not None else None,
    )


def _nulls_not_distinct(
    item: sa.PrimaryKeyConstraint | sa.UniqueConstraint | sa.Index,
) -> bool:
    # An omitted option and explicit NULLS DISTINCT have the same semantics.
    return item.dialect_kwargs.get("postgresql_nulls_not_distinct") is True


def _key(key: sa.PrimaryKeyConstraint | sa.UniqueConstraint) -> KeySchema:
    return KeySchema(
        columns=tuple(str(c.name) for c in key.columns),
        name=str(key.name) if key.name is not None else None,
        nulls_not_distinct=_nulls_not_distinct(key),
    )


def _foreign_key(key: sa.ForeignKeyConstraint) -> ForeignKeySchema:
    # Use the resolved columns, keeping each local/remote pair in declaration order.
    try:
        targets = tuple(element.column for element in key.elements)
    except sa.exc.NoReferenceError as error:
        raise UnsupportedSchemaError(
            f"Unresolved foreign key {key.name!r} on {key.table.fullname}."
        ) from error
    # referred_table describes only the first pair. A later Column may come
    # from another MetaData collection even if its qualified name is identical.
    target = key.referred_table
    local_target = key.table.metadata.tables.get(target.key)
    for column in targets:
        if local_target is None or not local_target.c.contains_column(column):
            raise UnsupportedSchemaError(
                f"Foreign key {key.name!r} on {key.table.fullname} references "
                f"{target.fullname}.{column.name} outside this snapshot."
            )
    return ForeignKeySchema(
        columns=tuple(str(element.parent.name) for element in key.elements),
        referenced_table=str(target.name),
        referenced_columns=tuple(str(c.name) for c in targets),
        name=str(key.name) if key.name is not None else None,
    )


def _index(table: sa.Table, index: sa.Index) -> IndexSchema:
    columns = tuple(str(c.name) for c in index.expressions if isinstance(c, sa.Column))
    if (
        len(columns) != len(index.expressions)
        or index.dialect_kwargs.get("postgresql_where") is not None
    ):
        raise UnsupportedSchemaError(
            f"Unsupported partial or expression index {index.name!r} on {table.fullname}."
        )
    return IndexSchema(
        name=str(index.name),
        columns=columns,
        unique=index.unique,
        nulls_not_distinct=_nulls_not_distinct(index),
    )


def _table(table: sa.Table) -> TableSchema:
    unique = [_key(k) for k in table.constraints if isinstance(k, sa.UniqueConstraint)]
    constraints = table.constraints.copy()
    for column in table.columns:
        constraints.update(column.constraints)
    checks = [
        CheckConstraintSchema(
            expression=_sql(k.sqltext),
            name=str(k.name) if k.name is not None else None,
        )
        for k in constraints
        if isinstance(k, sa.CheckConstraint)
    ]
    foreign = [_foreign_key(k) for k in table.foreign_key_constraints]
    # SQLAlchemy stores constraints and indexes in sets. Keep snapshots repeatable.
    foreign.sort(
        key=lambda k: (
            k.name or "",
            k.columns,
            k.referenced_table,
            k.referenced_columns,
        )
    )
    unique.sort(key=lambda k: (k.name or "", k.columns, k.nulls_not_distinct))
    checks.sort(key=lambda k: (k.name or "", k.expression))
    indexes = sorted(table.indexes, key=lambda i: str(i.name))
    return TableSchema(
        name=str(table.name),
        columns=tuple(_column(c) for c in table.columns),
        primary_key=_key(table.primary_key) if table.primary_key.columns else None,
        foreign_keys=tuple(foreign),
        unique_constraints=tuple(unique),
        check_constraints=tuple(checks),
        indexes=tuple(_index(table, i) for i in indexes),
    )


def to_database_schema(metadata: sa.MetaData) -> DatabaseSchema:
    """Build a detached snapshot of the single schema returned by inspect_schema."""
    if not metadata.schema:
        raise UnsupportedSchemaError("Expected metadata with an explicit schema name.")
    for table in metadata.tables.values():
        if table.schema != metadata.schema:
            raise UnsupportedSchemaError(
                f"Table {table.fullname} is outside schema {metadata.schema!r}."
            )
    tables = sorted(metadata.tables.values(), key=lambda t: t.name)
    return DatabaseSchema(str(metadata.schema), tuple(_table(t) for t in tables))
