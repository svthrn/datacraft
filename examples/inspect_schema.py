"""Inspect the local Compose database with the read-only DataCraft role."""

import os

from sqlalchemy import URL, text

from datacraft.database.connection import DatabaseConnectionError, connect_readonly
from datacraft.database.converter import UnsupportedSchemaError, to_database_schema
from datacraft.database.inspector import (
    AmbiguousForeignKeyError,
    CrossSchemaForeignKeyError,
    SchemaNotFoundError,
    inspect_schema,
)


def main() -> None:
    password = os.environ.get("DATACRAFT_DB_PASSWORD")
    if not password:
        raise SystemExit(
            "Set DATACRAFT_DB_PASSWORD and run with uv run --env-file .env."
        )

    try:
        port = int(os.environ.get("DATACRAFT_DB_PORT", "55432"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise SystemExit(
            "DATACRAFT_DB_PORT must be an integer from 1 to 65535."
        ) from None

    url = URL.create(
        "postgresql+psycopg",
        username="datacraft",
        password=password,
        host="127.0.0.1",
        port=port,
        database="datacraft_dev",
    )
    try:
        with connect_readonly(url) as connection:
            database, role = connection.execute(
                text("SELECT current_database(), current_user")
            ).one()
            metadata = inspect_schema(connection)
        schema = to_database_schema(metadata)
    except (
        AmbiguousForeignKeyError,
        DatabaseConnectionError,
        SchemaNotFoundError,
        CrossSchemaForeignKeyError,
        UnsupportedSchemaError,
    ) as error:
        raise SystemExit(str(error)) from None

    print(f"Connected to {database} as {role}")
    for table in schema.tables:
        columns = ", ".join(column.name for column in table.columns)
        print(f"{schema.name}.{table.name} ({columns})")
        for key in table.foreign_keys:
            for source, target in zip(key.columns, key.referenced_columns, strict=True):
                print(f"  {source} -> {schema.name}.{key.referenced_table}.{target}")


if __name__ == "__main__":
    main()
