"""Compare Kahn's algorithm with the NetworkX sort used by DataCraft."""

from __future__ import annotations

from heapq import heapify, heappop, heappush

import networkx as nx


def kahn_order(graph: nx.DiGraph[str]) -> tuple[str, ...]:
    """Count unmet parents without modifying the original graph."""
    remaining = dict(graph.in_degree())
    ready = [table for table, count in remaining.items() if count == 0]
    heapify(ready)
    order: list[str] = []

    while ready:
        parent = heappop(ready)
        order.append(parent)
        for child in graph.successors(parent):
            remaining[child] -= 1
            if remaining[child] == 0:
                heappush(ready, child)

    if len(order) != len(graph):
        raise ValueError("A cycle prevents a complete insertion order.")
    return tuple(order)


def main() -> None:
    shop: nx.DiGraph[str] = nx.DiGraph()
    shop.add_edges_from(
        [
            ("users", "orders"),
            ("orders", "order_items"),
            ("products", "order_items"),
        ]
    )
    print("Kahn     ", " -> ".join(kahn_order(shop)))
    print("NetworkX ", " -> ".join(nx.lexicographical_topological_sort(shop)))


if __name__ == "__main__":
    main()
