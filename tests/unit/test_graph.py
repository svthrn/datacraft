from dataclasses import replace
from itertools import permutations

import pytest

from datacraft.dependencies.graph import (
    DependencyCycleError,
    DependencyError,
    build_dependency_graph,
    insertion_order,
)
from datacraft.schema.models import (
    ColumnSchema,
    ColumnType,
    DatabaseSchema,
    ForeignKeySchema,
    KeySchema,
    TableSchema,
)


def _table(name: str, *parents: str) -> TableSchema:
    columns = [ColumnSchema("id", ColumnType.INTEGER, nullable=False)]
    keys = []
    for i, parent in enumerate(parents):
        column = f"ref_{i}"
        columns.append(ColumnSchema(column, ColumnType.INTEGER, nullable=False))
        keys.append(ForeignKeySchema((column,), parent, ("id",), name=f"{name}_fk_{i}"))
    return TableSchema(
        name,
        columns=tuple(columns),
        primary_key=KeySchema(("id",)),
        foreign_keys=tuple(keys),
    )


def test_empty_schema_has_no_work() -> None:
    assert insertion_order(DatabaseSchema("shop")) == ()


def test_graph_keeps_isolated_tables_and_counts_each_parent_once() -> None:
    schema = DatabaseSchema(
        "shop",
        (_table("messages", "users", "users"), _table("users"), _table("logs")),
    )

    graph = build_dependency_graph(schema)
    assert set(graph) == {"logs", "messages", "users"}
    assert set(graph.edges) == {("users", "messages")}
    assert insertion_order(schema) == ("logs", "users", "messages")


def test_shop_order_is_independent_of_table_and_foreign_key_order() -> None:
    for parents in permutations(("orders", "products")):
        tables = (
            _table("users"),
            _table("orders", "users"),
            _table("products"),
            _table("order_items", *parents),
        )
        for snapshot in permutations(tables):
            assert insertion_order(DatabaseSchema("shop", snapshot)) == (
                "products",
                "users",
                "orders",
                "order_items",
            )


def test_newly_ready_table_competes_with_all_other_ready_tables() -> None:
    schema = DatabaseSchema(
        "shop",
        (_table("z"), _table("b"), _table("a", "b"), _table("c", "z")),
    )

    # Processing b unlocks a, which sorts before the already available z.
    assert insertion_order(schema) == ("b", "a", "z", "c")


def test_missing_parent_is_not_added_as_an_implicit_node() -> None:
    schema = DatabaseSchema("shop", (_table("orders", "users"),))

    with pytest.raises(DependencyError) as error:
        build_dependency_graph(schema)
    message = str(error.value)
    assert "shop.orders" in message
    assert "orders_fk_0" in message
    assert "users" in message


def test_duplicate_table_names_cannot_collapse_into_one_node() -> None:
    schema = DatabaseSchema("shop", (_table("users"), _table("users")))

    with pytest.raises(DependencyError, match=r"shop\.users"):
        insertion_order(schema)


def test_unnamed_self_reference_reports_table_and_column() -> None:
    employees = _table("employees", "employees")
    key = replace(employees.foreign_keys[0], name=None)
    schema = DatabaseSchema("hr", (replace(employees, foreign_keys=(key,)),))

    with pytest.raises(DependencyCycleError) as error:
        insertion_order(schema)
    assert error.value.cycle == ("employees", "employees")
    assert "employees -> employees" in str(error.value)
    assert "ref_0" in str(error.value)


def test_cycle_reports_only_the_involved_tables_and_constraints() -> None:
    tables = (
        _table("users"),
        _table("c", "b"),
        _table("a", "users", "c"),
        _table("b", "a", "a"),
        _table("blocked", "c"),
    )

    reversed_tables = tuple(
        replace(table, foreign_keys=table.foreign_keys[::-1]) for table in tables[::-1]
    )
    messages = set()
    for snapshot in (tables, reversed_tables):
        with pytest.raises(DependencyCycleError) as error:
            insertion_order(DatabaseSchema("shop", snapshot))
        assert error.value.cycle == ("a", "b", "c", "a")
        message = str(error.value)
        assert "a -> b -> c -> a" in message
        for name in ("a_fk_1", "b_fk_0", "b_fk_1", "c_fk_0"):
            assert name in message
        assert "a_fk_0" not in message
        assert "blocked" not in message
        messages.add(message)
    assert len(messages) == 1
