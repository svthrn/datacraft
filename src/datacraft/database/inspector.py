from sqlalchemy import Connection, MetaData, inspect


class SchemaNotFoundError(Exception):
    """The requested PostgreSQL schema does not exist."""


def inspect_schema(connection: Connection, schema: str = "public") -> MetaData:
    """Reflect tables in one schema without following foreign keys into others."""
    if not schema.strip():
        raise ValueError("A schema name is required.")
    if not inspect(connection).has_schema(schema):
        raise SchemaNotFoundError(f"Schema {schema!r} does not exist.")

    metadata = MetaData(schema=schema)
    metadata.reflect(
        bind=connection,
        resolve_fks=False,
        postgresql_ignore_search_path=True,
    )
    return metadata
