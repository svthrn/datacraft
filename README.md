# DataCraft

DataCraft is a Python CLI in early development. Its goal is to generate
test data for an existing PostgreSQL schema while respecting foreign keys
and column constraints.

**Current status** — The package builds and the CLI supports `--help` and
`--version`. Schema inspection and data generation are planned.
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

## Database safety

This milestone runs entirely offline after dependency installation and
requires no database. Future development and integration tests will use
disposable PostgreSQL databases. Keep real connection strings out of the
repository.
