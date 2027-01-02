"""Immutable descriptions of a single PostgreSQL schema."""

from dataclasses import dataclass
from enum import StrEnum


class ColumnType(StrEnum):
    SMALLINT = "SMALLINT"
    INTEGER = "INTEGER"
    BIGINT = "BIGINT"
    VARCHAR = "VARCHAR"
    TEXT = "TEXT"
    BOOLEAN = "BOOLEAN"
    NUMERIC = "NUMERIC"
    DATE = "DATE"
    TIMESTAMP = "TIMESTAMP"
    TIMESTAMPTZ = "TIMESTAMPTZ"
    UUID = "UUID"


class IdentityMode(StrEnum):
    ALWAYS = "ALWAYS"
    BY_DEFAULT = "BY DEFAULT"


@dataclass(frozen=True, slots=True)
class ColumnSchema:
    name: str
    data_type: ColumnType
    nullable: bool
    length: int | None = None
    precision: int | None = None
    scale: int | None = None
    default: str | None = None
    identity: IdentityMode | None = None
    computed: str | None = None


@dataclass(frozen=True, slots=True)
class KeySchema:
    """Columns of a primary key or a unique constraint, in declared order."""

    columns: tuple[str, ...]
    name: str | None = None
    nulls_not_distinct: bool = False


@dataclass(frozen=True, slots=True)
class ForeignKeySchema:
    columns: tuple[str, ...]
    referenced_table: str
    referenced_columns: tuple[str, ...]
    name: str | None = None


@dataclass(frozen=True, slots=True)
class CheckConstraintSchema:
    expression: str
    name: str | None = None


@dataclass(frozen=True, slots=True)
class IndexSchema:
    name: str
    columns: tuple[str, ...]
    unique: bool
    nulls_not_distinct: bool = False


@dataclass(frozen=True, slots=True)
class TableSchema:
    name: str
    columns: tuple[ColumnSchema, ...]
    primary_key: KeySchema | None = None
    foreign_keys: tuple[ForeignKeySchema, ...] = ()
    unique_constraints: tuple[KeySchema, ...] = ()
    check_constraints: tuple[CheckConstraintSchema, ...] = ()
    indexes: tuple[IndexSchema, ...] = ()

    def column(self, name: str) -> ColumnSchema:
        for column in self.columns:
            if column.name == name:
                return column
        raise KeyError(name)


@dataclass(frozen=True, slots=True)
class DatabaseSchema:
    name: str
    tables: tuple[TableSchema, ...] = ()

    def table(self, name: str) -> TableSchema:
        for table in self.tables:
            if table.name == name:
                return table
        raise KeyError(name)
