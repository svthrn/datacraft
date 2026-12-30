from sqlalchemy import Connection, MetaData, inspect, text


class SchemaNotFoundError(Exception):
    """The requested PostgreSQL schema does not exist."""


class CrossSchemaForeignKeyError(ValueError):
    """A table in the selected schema references a table outside it."""


def _check_foreign_key_targets(connection: Connection, schema: str) -> None:
    # Compare namespace IDs before reflection can bind an FK to a local namesake.
    query = text("""
        SELECT fk.conname, src.relname, target_ns.nspname, target.relname
        FROM pg_catalog.pg_constraint AS fk
        JOIN pg_catalog.pg_class AS src ON src.oid = fk.conrelid
        JOIN pg_catalog.pg_class AS target ON target.oid = fk.confrelid
        JOIN pg_catalog.pg_namespace AS src_ns ON src_ns.oid = src.relnamespace
        JOIN pg_catalog.pg_namespace AS target_ns ON target_ns.oid = target.relnamespace
        WHERE fk.contype = 'f'
          AND src_ns.nspname = :schema
          AND src.relnamespace <> target.relnamespace
        ORDER BY src.relname, fk.conname
        LIMIT 1
    """)
    row = connection.execute(query, {"schema": schema}).one_or_none()
    if row is not None:
        constraint, source, target_schema, target = row
        raise CrossSchemaForeignKeyError(
            f"Unsupported cross-schema foreign key {constraint!r} "
            f"from {schema}.{source} to {target_schema}.{target}."
        )


def inspect_schema(connection: Connection, schema: str = "public") -> MetaData:
    """Reflect one schema after checking that its foreign keys stay inside it."""
    if not schema.strip():
        raise ValueError("A schema name is required.")
    if not inspect(connection).has_schema(schema):
        raise SchemaNotFoundError(f"Schema {schema!r} does not exist.")

    _check_foreign_key_targets(connection, schema)
    metadata = MetaData(schema=schema)
    metadata.reflect(
        bind=connection,
        resolve_fks=False,
        postgresql_ignore_search_path=True,
    )
    return metadata
