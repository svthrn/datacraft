# DataCraft

DataCraft is a Python CLI in early development. Its goal is to generate
test data for an existing PostgreSQL schema while respecting foreign keys
and column constraints.

**Current status** — The CLI supports `--help` and `--version`. Docker Compose
can start an isolated PostgreSQL example. The Python schema inspector and
data generation are still in development.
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
| `uv run pytest` | CLI output and exit codes in a separate Python process |
| `uv run ruff check .` | Python errors, common bugs, imports and outdated syntax |
| `uv run ruff format --check .` | Formatting without changing files |
| `uv run mypy src tests` | Strict type checking for the package and tests |
| `uv build` | Source distribution and wheel creation in `dist/` |

Run `uv run ruff format .` to apply formatting. When changing dependencies,
use `uv add` for runtime packages or `uv add --dev` for development tools.
Commit changes to `pyproject.toml` and `uv.lock` together.

## Local PostgreSQL example

The CLI checks above work without Docker. For database development, use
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
