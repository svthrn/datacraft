"""Plan an insertion order without a database connection."""

from __future__ import annotations

import networkx as nx

from datacraft.schema.models import DatabaseSchema, ForeignKeySchema


class DependencyError(ValueError):
    """The schema cannot be ordered for insertion."""


class DependencyCycleError(DependencyError):
    """A closed path of tables and the foreign keys responsible for it."""

    def __init__(self, cycle: tuple[str, ...], foreign_keys: tuple[str, ...]) -> None:
        self.cycle = cycle
        self.foreign_keys = foreign_keys
        super().__init__(
            f"Circular dependency detected ({' -> '.join(cycle)}). "
            f"Involved foreign keys are {', '.join(foreign_keys)}."
        )


def _key_label(schema: str, child: str, key: ForeignKeySchema) -> str:
    label = repr(key.name) if key.name else f"({', '.join(key.columns)})"
    return f"{label} on {schema}.{child}"


def build_dependency_graph(schema: DatabaseSchema) -> nx.DiGraph[str]:
    """Return one edge per parent-child pair, including all isolated tables."""
    graph: nx.DiGraph[str] = nx.DiGraph()
    # Stable node and successor order also makes cycle discovery repeatable.
    tables = sorted(schema.tables, key=lambda table: table.name)
    for table in tables:
        if table.name in graph:
            raise DependencyError(f"Duplicate table {schema.name}.{table.name}.")
        graph.add_node(table.name)

    for table in tables:
        for key in table.foreign_keys:
            # add_edge would silently create a node for a missing parent.
            if key.referenced_table not in graph:
                raise DependencyError(
                    f"Foreign key {_key_label(schema.name, table.name, key)} "
                    f"references missing table {schema.name}.{key.referenced_table}."
                )
            graph.add_edge(key.referenced_table, table.name)
    return graph


def _cycle_error(
    schema: DatabaseSchema, graph: nx.DiGraph[str]
) -> DependencyCycleError:
    edges: list[tuple[str, str]] = nx.find_cycle(graph)
    cycle = (edges[0][0], *(child for _, child in edges))
    tables = {table.name: table for table in schema.tables}
    # Preserve path order and sort parallel constraints within each edge.
    foreign_keys = []
    for parent, child in edges:
        labels = (
            _key_label(schema.name, child, key)
            for key in tables[child].foreign_keys
            if key.referenced_table == parent
        )
        foreign_keys.extend(sorted(labels))
    return DependencyCycleError(cycle, tuple(foreign_keys))


def insertion_order(schema: DatabaseSchema) -> tuple[str, ...]:
    """Choose the smallest available table name at each step."""
    graph = build_dependency_graph(schema)
    try:
        return tuple(nx.lexicographical_topological_sort(graph))
    except nx.NetworkXUnfeasible as error:
        raise _cycle_error(schema, graph) from error
