"""Bounded read-only queries over one run-scoped GraphStore."""
from __future__ import annotations

from collections import deque
from typing import Any

from tempera.graph.models import GraphEdge, GraphNode, NodeType
from tempera.graph.overview import GraphOverview
from tempera.graph.store import GraphStore

_MAX_FACT_LIMIT = 50
_MAX_TRACE_DEPTH = 5
_MAX_TRACE_NODES = 50


def graph_overview(
    store: GraphStore,
    *,
    max_facts: int = 20,
    max_recent: int = 10,
    max_chars: int = 6000,
) -> dict[str, Any]:
    return GraphOverview.from_store(
        store,
        max_facts=max_facts,
        max_recent=max_recent,
        max_chars=max_chars,
    ).to_dict()


def node_detail(store: GraphStore, node_id: str) -> dict[str, Any]:
    node = _require_node(store, node_id)
    return {
        "node": node.to_dict(),
        "incoming": [_edge_summary(edge) for edge in store.incoming(node.node_id)],
        "outgoing": [_edge_summary(edge) for edge in store.outgoing(node.node_id)],
    }


def list_facts(
    store: GraphStore,
    *,
    fact_type: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= _MAX_FACT_LIMIT:
        raise ValueError(f"limit must be between 1 and {_MAX_FACT_LIMIT}")
    facts = [
        node
        for node in store.nodes(node_type=NodeType.FACT)
        if fact_type is None or node.payload.get("fact_type") == fact_type
    ]
    return [node.to_dict() for node in facts[-limit:]]


def trace_path(
    store: GraphStore,
    node_id: str,
    *,
    direction: str = "both",
    max_depth: int = 2,
) -> dict[str, Any]:
    if direction not in {"incoming", "outgoing", "both"}:
        raise ValueError("direction must be incoming, outgoing, or both")
    if (
        isinstance(max_depth, bool)
        or not isinstance(max_depth, int)
        or not 1 <= max_depth <= _MAX_TRACE_DEPTH
    ):
        raise ValueError(f"max_depth must be between 1 and {_MAX_TRACE_DEPTH}")
    root = _require_node(store, node_id)
    queue: deque[tuple[str, int]] = deque([(root.node_id, 0)])
    nodes: dict[str, GraphNode] = {root.node_id: root}
    edges: dict[str, GraphEdge] = {}
    truncated = False

    while queue:
        current_id, depth = queue.popleft()
        if depth >= max_depth:
            continue
        adjacent: list[tuple[GraphEdge, str]] = []
        if direction in {"incoming", "both"}:
            adjacent.extend(
                (edge, edge.source_node_id) for edge in store.incoming(current_id)
            )
        if direction in {"outgoing", "both"}:
            adjacent.extend(
                (edge, edge.target_node_id) for edge in store.outgoing(current_id)
            )
        for edge, next_id in sorted(adjacent, key=lambda item: item[0].edge_id):
            edges[edge.edge_id] = edge
            if next_id in nodes:
                continue
            if len(nodes) >= _MAX_TRACE_NODES:
                truncated = True
                continue
            nodes[next_id] = store.get_node(next_id)
            queue.append((next_id, depth + 1))

    return {
        "root_node_id": root.node_id,
        "direction": direction,
        "max_depth": max_depth,
        "nodes": [nodes[key].to_dict() for key in sorted(nodes)],
        "edges": [_edge_summary(edges[key]) for key in sorted(edges)],
        "truncated": truncated,
    }


def _require_node(store: GraphStore, node_id: str) -> GraphNode:
    try:
        return store.get_node(node_id)
    except KeyError as exc:
        raise ValueError(f"graph node를 찾을 수 없습니다: {node_id}") from exc


def _edge_summary(edge: GraphEdge) -> dict[str, str]:
    return {
        "edge_id": edge.edge_id,
        "relation": edge.relation.value,
        "source_node_id": edge.source_node_id,
        "target_node_id": edge.target_node_id,
    }
