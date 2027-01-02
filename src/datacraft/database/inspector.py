from sqlalchemy import Connection, MetaData, inspect, text


class SchemaNotFoundError(Exception):
    """The requested PostgreSQL schema does not exist."""


class CrossSchemaForeignKeyError(ValueError):
    """A table in the selected schema references a table outside it."""


class AmbiguousForeignKeyError(ValueError):
    """Reflection would lose the boundary between a table and a column name."""


def _check_foreign_key_targets(connection: Connection, schema: str) -> None:
    # Reflection joins the target identifiers with dots and parses the last
    # segment as the column. Check every target column while the names are separate.
    query = text("""
        SELECT fk.conname, src.relname, target_ns.nspname, target.relname, col.attname
        FROM pg_catalog.pg_constraint AS fk
        JOIN pg_catalog.pg_class AS src ON src.oid = fk.conrelid
        JOIN pg_catalog.pg_class AS target ON target.oid = fk.confrelid
        JOIN pg_catalog.pg_attribute AS col
          ON col.attrelid = fk.confrelid AND col.attnum = ANY(fk.confkey)
        JOIN pg_catalog.pg_namespace AS src_ns ON src_ns.oid = src.relnamespace
        JOIN pg_catalog.pg_namespace AS target_ns ON target_ns.oid = target.relnamespace
        WHERE fk.contype = 'f'
          AND src_ns.nspname = :schema
          AND (src.relnamespace <> target.relnamespace OR strpos(col.attname, '.') > 0)
        ORDER BY (src.relnamespace <> target.relnamespace) DESC,
                 src.relname, fk.conname, col.attnum
        LIMIT 1
    """)
    row = connection.execute(query, {"schema": schema}).one_or_none()
    if row is None:
        return
    constraint, source, target_schema, target, column = row
    if target_schema != schema:
        raise CrossSchemaForeignKeyError(
            f"Unsupported cross-schema foreign key {constraint!r} "
            f"from {schema}.{source} to {target_schema}.{target}."
        )
    raise AmbiguousForeignKeyError(
        f"Cannot reflect foreign key {constraint!r} from {schema}.{source} "
        f"to {schema}.{target}. Target column {column!r} contains a dot."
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
