# DataCraft

DataCraft is a Python CLI in early development. Its goal is to generate
test data for an existing PostgreSQL schema while respecting foreign keys
and column constraints.

**Current status** — The Python API can inspect a PostgreSQL schema in a
read-only transaction, convert it into immutable Python models and plan
a deterministic table insertion order. The CLI supports `--help` and
`--version`. The `inspect` command and data generation are planned.
See the [roadmap](ROADMAP.md) for milestones and MVP limits.

## Run from a checkout

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
open a terminal in the repository root. The package requires Python 3.12
or newer. The development environment uses the 3.12 series selected by
[`.python-version`](.python-version).

```sh
uv sync --locked
uv run datacraft --version
uv run datacraft --help
```

`uv sync --locked` creates a local `.venv` and installs the project in
editable mode, along with the development tools recorded in `uv.lock`.
It fails if the lockfile needs an update. Use `uv run` to run commands
inside that environment without activating it in your shell.

The console command and `uv run python -m datacraft` both call
[`main()`](src/datacraft/__main__.py). The command reads the version from
the installed package metadata defined in [`pyproject.toml`](pyproject.toml).

## Development checks

| Command | What it checks |
| --- | --- |
| `uv run pytest` | Full suite, including PostgreSQL integration tests (requires Docker) |
| `uv run pytest -m "not integration"` | CLI, connection handling, schema models and table ordering without Docker |
| `uv run pytest -m integration` | Inspection, reader privileges, schema conversion and table ordering against PostgreSQL with Testcontainers |
| `uv run ruff check .` | Python errors, common bugs, imports and outdated syntax |
| `uv run ruff format --check .` | Formatting without changing files |
| `uv run mypy` | Strict type checking for the package, tests and Python examples |
| `uv build` | Source distribution and wheel creation in `dist/` |

Run `uv run ruff format .` to apply formatting. When changing dependencies,
use `uv add` for runtime packages or `uv add --dev` for development tools.
Commit changes to `pyproject.toml` and `uv.lock` together.

### PostgreSQL integration tests

Start Docker Engine with Linux containers, then run the tests from the
repository root. No `.env` file or running Compose service is required.

```sh
uv sync --locked
uv run pytest -v tests/integration
```

The first run may download `postgres:16-alpine` and Ryuk, the Testcontainers
cleanup service. If Docker is unavailable, the integration tests fail during
setup. Use `uv run pytest -m "not integration"` for a Docker-free run.

The [pytest fixtures](tests/integration/conftest.py) start one disposable
PostgreSQL container per test session with a dynamically assigned host port
and fresh passwords. Before startup, Testcontainers copies the same
[initialization script](docker/postgres/init.sql) and [shop schema](examples/schema.sql)
used by Compose. The test database has its own storage and can run alongside
the local example.

Ordinary tests open a fresh read-only connection as `datacraft`. Tests that
create schemas, tables or views use an admin connection and switch to
`datacraft` for inspection within the same transaction. Closing the
connection rolls back those changes. At session teardown, Testcontainers
removes the container. Run
`uv run pytest -m integration --setup-show` to see the fixture lifecycle.

## Local PostgreSQL example

The CLI and unit tests work without Docker. For database development, use
a local Docker Engine running Linux containers and Docker Compose with
`up --wait` support. Check `docker context show` before starting the stack.

### First start

1. If `.env` is missing, copy [`.env.example`](.env.example) to `.env`.
   Set `DATACRAFT_ADMIN_PASSWORD` and `DATACRAFT_DB_PASSWORD` to different
   random passwords for this example. The first is for PostgreSQL setup,
   the second is for the `datacraft` reader. Keep `.env` local.
2. Run these commands from the repository root.

```sh
docker compose config --quiet
docker compose up --detach --wait --wait-timeout 90 postgres
docker compose ps
docker compose port postgres 5432
```

The [Compose project](compose.yaml) uses `postgres:16-alpine` and publishes
the database on `127.0.0.1:55432`. To change the host port, edit
`DATACRAFT_DB_PORT` in `.env` and rerun the start command. The container
port stays at 5432. The health check logs in over TCP as `datacraft` and
checks access to `public.order_items`.

### Inspect from Python

With the Compose service healthy, run the [inspection example](examples/inspect_schema.py)
from the repository root.

```sh
uv run --env-file .env python examples/inspect_schema.py
```

The example uses the local `datacraft` reader and the host port from `.env`.
It prints table names, columns and foreign key targets from the
PostgreSQL catalog. For example, `public.orders.user_id` references
`public.users.id`.

For another disposable database, pass a SQLAlchemy `URL` object or a
connection string to the Python API. This snippet expects a separate
`DATACRAFT_DATABASE_URL` environment variable. Use `postgresql://` or
`postgresql+psycopg://` with an explicit database name. Both select psycopg 3.
The database name in the path determines the target. A single matching
`dbname` query value is redundant and is removed. Empty, repeated or
conflicting values raise `DatabaseConnectionError` before any connection attempt.
An explicit port, whether in the address or the `port` query parameter,
must be a decimal integer from 1 through 65535. Omit the port to use the
driver default. Invalid ports and incompatible host/port options raise
`DatabaseConnectionError` before the driver connects.

```python
import os

from datacraft.database.connection import connect_readonly
from datacraft.database.inspector import inspect_schema

with connect_readonly(os.environ["DATACRAFT_DATABASE_URL"]) as connection:
    metadata = inspect_schema(connection, schema="public")

for name, table in sorted(metadata.tables.items()):
    print(name, list(table.columns.keys()))
```

For passwords containing special characters, use `URL.create` with the
original password as shown in the example. When using a connection string,
percent-encode the password. Keep connection strings out of logs and Git.

`connect_readonly` owns the engine for one inspection. It defaults to a
five-second connection timeout and uses a read-only `REPEATABLE READ`
transaction. Exiting the block closes the connection and disposes the pool.
The reflected SQLAlchemy `MetaData` remains available afterwards.

`inspect_schema` loads tables in the selected schema, including columns,
types, nullability, identity columns, defaults, primary and foreign keys,
unique and check constraints, and indexes. It skips views. If a table in
the selected schema references another schema, inspection stops before
reflection with `CrossSchemaForeignKeyError` naming the constraint and both
tables. Incoming references from other schemas are allowed.

If a foreign key targets a column whose name contains a dot, inspection
raises `AmbiguousForeignKeyError` before reflection. SQLAlchemy could otherwise
resolve `parent."ext.id"` as `"parent.ext".id`. Dots in table names and
source column names remain supported. A missing schema raises
`SchemaNotFoundError`. An existing empty schema returns empty metadata.
Reading a `CHECK` expression does not imply support for generating values
that satisfy it.

### Work with a schema after disconnecting

The [converter](src/datacraft/database/converter.py) accepts the `MetaData`
from `inspect_schema` above. It makes no queries. For the example shop,
you can inspect the price limits and foreign keys after the connection closes.

```python
from datacraft.database.converter import to_database_schema
from datacraft.schema.models import ColumnType

schema = to_database_schema(metadata)
price = schema.table("products").column("price")
assert price.data_type is ColumnType.NUMERIC
assert (price.precision, price.scale) == (10, 2)

for key in schema.table("order_items").foreign_keys:
    print(key.columns, key.referenced_table, key.referenced_columns)
```

The [models](src/datacraft/schema/models.py) use frozen dataclasses, tuples
and enums from the standard library. Tables are sorted by name. Columns and
key pairs retain their declared order. Every referenced column must belong
to the same target table in the supplied metadata, even when another table
has the same name. Lookups use unqualified names within one schema and
raise `KeyError` for an unknown table or column.

The converter recognizes `SMALLINT`, `INTEGER`, `BIGINT`, `VARCHAR`, `TEXT`,
`BOOLEAN`, `NUMERIC`, `DATE`, `TIMESTAMP`, `TIMESTAMPTZ` and `UUID`.
It keeps identity modes separate from server defaults and generated
expressions. It records composite keys and SQL expressions for inspection.
Generating data for composite keys or arbitrary checks remains outside the MVP.

For unique constraints and unique indexes, `nulls_not_distinct` is `True`
when PostgreSQL treats two nulls as equal for uniqueness checks. For example,
a nullable email column with `UNIQUE NULLS NOT DISTINCT` allows only one null.
The default `UNIQUE` behavior permits multiple nulls and maps to `False`.

Use the original SQLAlchemy metadata for other types, partial indexes or
expression indexes. Conversion raises `UnsupportedSchemaError` for those
cases and for unresolved or out-of-schema references.

### Plan the insertion order

Pass the detached `schema` from the previous example to the
[dependency planner](src/datacraft/dependencies/graph.py). It works in
memory and makes no database queries or writes.

```python
from datacraft.dependencies.graph import insertion_order

order = insertion_order(schema)
assert order == ("products", "users", "orders", "order_items")
```

Each edge in the NetworkX directed graph goes from the referenced parent
to the child that needs it. For the shop, `users` must precede `orders`.
Both `orders` and `products` must precede `order_items`. Multiple foreign
keys to the same parent count as one dependency for ordering. The schema
retains each key. Tables without edges are included, and an empty schema
returns `()`.

When several tables are ready, the planner picks the smallest name in
Python string order. A newly ready table competes immediately with all
other ready tables. Run the [Kahn example](examples/kahn.py) without
Docker to compare a priority queue implementation with NetworkX.

```sh
uv run python examples/kahn.py
```

`build_dependency_graph(schema)` exposes the graph for inspection. A
duplicate table name or missing parent raises `DependencyError`.
`insertion_order(schema)` raises its subclass `DependencyCycleError` for
a cycle, including a self-reference. Its `cycle` attribute holds one
closed path such as `("departments", "employees", "departments")`.
`foreign_keys` identifies the constraints along that path. The caller
receives a complete order or an exception.

All foreign keys count as dependencies, including nullable and deferred
references. The planner does not attempt multi-pass inserts. An order
alone cannot guarantee that values can be generated for composite keys
or arbitrary `CHECK` expressions.

### Check the database

Connect to database `datacraft_dev` as `datacraft`. The reader has
`SELECT` on the four example tables. Use the following command in
PowerShell or a POSIX shell to start the container's interactive client.

```sh
docker compose exec postgres sh -c 'PGPASSWORD="$DATACRAFT_DB_PASSWORD" psql -X -h 127.0.0.1 -U datacraft -d "$POSTGRES_DB"'
```

In `psql`, run `\dt public.*` to list tables, `\d public.order_items` to
inspect its columns and constraints, and `\q` to exit.

The [smoke test](tests/smoke/postgres.sql) verifies the database, role,
table access and lack of write privileges. It reports the row counts.
All four tables start empty.

```powershell
Get-Content -Raw tests/smoke/postgres.sql | docker compose exec -T postgres sh -c 'PGPASSWORD="$DATACRAFT_DB_PASSWORD" psql -X -h 127.0.0.1 -U datacraft -d "$POSTGRES_DB"'
```

On a POSIX shell, use the same command with `cat tests/smoke/postgres.sql`
on the left side of the pipe.

### Lifecycle and safety

The [initialization script](docker/postgres/init.sql) applies the
[shop schema](examples/schema.sql) and creates the reader only when the
PostgreSQL data directory is empty. Editing SQL or changing passwords
in `.env` does not update an existing database.

- `docker compose stop postgres` stops the database and keeps its data.
- `docker compose up --detach --wait postgres` starts it again.
- `docker compose down` removes the container and network, keeping the named volume.
- **Destructive** — `docker compose down --volumes` deletes the project's
  database volume. Use it only to discard this disposable example. The
  next start initializes an empty cluster from the current files.

Use synthetic data only. Keep real credentials and connection strings out
of the repository. Avoid sharing the output of `docker compose config`
without `--quiet`, as it can contain passwords.
