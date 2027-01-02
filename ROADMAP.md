# DataCraft roadmap

## Target for v0.1.0

Given an existing schema in a disposable PostgreSQL database, generate
repeatable test data for empty tables in dependency order. A first
end-to-end example will use `users`, `products`, `orders` and `order_items`.
Each order must reference an existing user and each item must
reference both an order and a product.

## Milestones

- [x] **1. Project setup** — Package DataCraft under `src/`, lock development
  dependencies, run CLI smoke tests, lint, type-check and build distributions.
- [x] **2. PostgreSQL inspection**
  - [x] **2.1. Local database** — Run the four-table example in Docker
    Compose. Verify TCP access, reader privileges and schema persistence.
  - [x] **2.2. Connection and inspection** — Use SQLAlchemy Core and
    psycopg to read tables, column types, keys, constraints, indexes and
    defaults in one read-only snapshot. Verify against the Compose database.
  - [x] **2.2.1. Review fixes** — Reject outbound cross-schema foreign keys
    before reflection and ambiguous database names or invalid ports before
    connecting. Cover all three cases with regression tests.
  - [x] **2.3. Integration tests** — Reuse the example schema and reader
    setup in a disposable PostgreSQL container per pytest session with
    Testcontainers. Verify inspection and privileges independently of Compose.
- [x] **3. Schema models** — Convert reflected PostgreSQL metadata into
  immutable Python models for tables, columns, keys, constraints and indexes.
  Test conversion offline and after disconnecting from PostgreSQL.
  - [x] **3.1. Review fixes** — Reject dotted foreign key target columns
    before reflection, preserve `NULLS NOT DISTINCT` on unique constraints
    and indexes, and validate every column of a composite foreign key.
- [x] **4. Dependency graph** — Use NetworkX to order parents before
  children, retain independent tables and break ties by table name.
  Report missing parents, duplicate tables and cycles with their foreign
  keys. Compare the result with a standalone Kahn example and test the
  planner with reflected PostgreSQL schemas.
- [ ] **5. Generators** — Choose seeded generators by name and type, enforce
  supported column limits, and allow custom Python generators.
- [ ] **6. Transactional writes** — Insert batches, collect generated keys,
  resolve child references and roll back all rows on failure.
- [ ] **7. Configuration** — Load YAML safely and validate table names,
  row counts and generator options against the schema with Pydantic.
- [ ] **8. CLI** — Implement `inspect`, `init`, `validate` and `generate`
  with Typer and Rich. Preview the generation plan without writes in
  `--dry-run` mode. Report progress and final counts.
- [ ] **9. Performance** — Benchmark elapsed time and peak memory at
  10,000, 100,000 and 1,000,000 rows before tuning batch sizes.
- [ ] **10. Release preparation** — Automate checks in CI, test the full
  CLI workflow, document supported schemas and prepare a licensed release.

## Initial limits

- Work within one PostgreSQL schema using single-column primary keys and
  foreign keys that reference those keys.
- Detect unsupported cases before writing. Report the affected table and
  constraint for composite keys, cyclic references and unsupported
  `CHECK` expressions. Keep database constraints enabled.
- Reproduce application-generated values for a fixed schema, configuration,
  seed and dependency set. PostgreSQL assigns its own sequence values and
  evaluates server defaults.
