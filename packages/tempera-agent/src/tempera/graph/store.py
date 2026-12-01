"""Persistent, run-scoped graph storage with structural validation."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from tempera.evidence.redaction import redact
from tempera.graph.models import (
    ALLOWED_EDGE_TYPES,
    EdgeRelation,
    GraphEdge,
    GraphNode,
    NodeType,
)


class GraphStore:
    def __init__(
        self,
        artifact_dir: str,
        *,
        run_id: str,
        secret_provider: Callable[[], tuple[str, ...]] | None = None,
    ) -> None:
        self.run_id = run_id
        self.secret_provider = secret_provider or (lambda: ())
        self.artifact_dir = Path(artifact_dir) / "graph"
        self.nodes_dir = self.artifact_dir / "nodes"
        self.edges_dir = self.artifact_dir / "edges"
        self.nodes_dir.mkdir(parents=True, exist_ok=True)
        self.edges_dir.mkdir(parents=True, exist_ok=True)
        self._nodes: dict[str, GraphNode] = {}
        self._edges: dict[str, GraphEdge] = {}
        self._outgoing_edges: dict[str, list[GraphEdge]] = {}
        self._incoming_edges: dict[str, list[GraphEdge]] = {}
        self._load()

    def _load(self) -> None:
        for path in sorted(self.nodes_dir.glob("node_*.json")):
            node = GraphNode.from_dict(json.loads(path.read_text(encoding="utf-8")))
            if node.run_id != self.run_id:
                raise ValueError(f"graph node {node.node_id}가 동일 run에 속하지 않습니다.")
            self._nodes[node.node_id] = node
        for path in sorted(self.edges_dir.glob("edge_*.json")):
            edge = GraphEdge.from_dict(json.loads(path.read_text(encoding="utf-8")))
            self._validate_edge(edge)
            self._edges[edge.edge_id] = edge
            self._index_edge(edge)

    def _index_edge(self, edge: GraphEdge) -> None:
        self._outgoing_edges.setdefault(edge.source_node_id, []).append(edge)
        self._incoming_edges.setdefault(edge.target_node_id, []).append(edge)

    def add_node(self, node: GraphNode) -> GraphNode:
        if node.run_id != self.run_id:
            raise ValueError("graph node는 GraphStore와 동일 run에 속해야 합니다.")
        safe_payload = redact(node.to_dict(), known_secrets=self.secret_provider())
        safe_node = GraphNode.from_dict(safe_payload)
        existing = self._nodes.get(node.node_id)
        if existing is not None:
            same_identity = (
                existing.run_id == safe_node.run_id
                and existing.node_type == safe_node.node_type
                and existing.ref_id == safe_node.ref_id
                and existing.payload == safe_node.payload
            )
            if not same_identity:
                raise ValueError(f"conflicting graph node: {node.node_id}")
            return existing
        (self.nodes_dir / f"{safe_node.node_id}.json").write_text(
            json.dumps(safe_node.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._nodes[safe_node.node_id] = safe_node
        return safe_node

    def add_edge(
        self,
        relation: EdgeRelation,
        source_node_id: str,
        target_node_id: str,
    ) -> GraphEdge:
        edge = GraphEdge.create(
            run_id=self.run_id,
            relation=relation,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
        )
        existing = self._edges.get(edge.edge_id)
        if existing is not None:
            return existing
        self._validate_edge(edge)
        (self.edges_dir / f"{edge.edge_id}.json").write_text(
            json.dumps(edge.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._edges[edge.edge_id] = edge
        self._index_edge(edge)
        return edge

    def _validate_edge(self, edge: GraphEdge) -> None:
        if edge.run_id != self.run_id:
            raise ValueError("graph edge는 GraphStore와 동일 run에 속해야 합니다.")
        if edge.source_node_id == edge.target_node_id:
            raise ValueError("graph self-edge는 허용되지 않습니다.")
        source = self._nodes.get(edge.source_node_id)
        target = self._nodes.get(edge.target_node_id)
        if source is None or target is None:
            raise ValueError("graph edge의 source와 target node가 먼저 저장되어야 합니다.")
        if source.run_id != target.run_id or source.run_id != self.run_id:
            raise ValueError("graph edge는 동일 run 내부 node만 연결할 수 있습니다.")
        expected = ALLOWED_EDGE_TYPES[edge.relation]
        if (source.node_type, target.node_type) != expected:
            raise ValueError(
                "허용되지 않은 edge 조합입니다: "
                f"{source.node_type.value} -{edge.relation.value}-> {target.node_type.value}"
            )

    def nodes(self, *, node_type: NodeType | None = None) -> tuple[GraphNode, ...]:
        nodes = sorted(self._nodes.values(), key=lambda node: (node.created_at, node.node_id))
        if node_type is not None:
            nodes = [node for node in nodes if node.node_type == node_type]
        return tuple(nodes)

    def edges(self, *, relation: EdgeRelation | None = None) -> tuple[GraphEdge, ...]:
        edges = sorted(self._edges.values(), key=lambda edge: (edge.created_at, edge.edge_id))
        if relation is not None:
            edges = [edge for edge in edges if edge.relation == relation]
        return tuple(edges)

    def get_node(self, node_id: str) -> GraphNode:
        return self._nodes[node_id]

    def find_node(self, node_type: NodeType, ref_id: str) -> GraphNode | None:
        return next(
            (
                node
                for node in self._nodes.values()
                if node.node_type == node_type and node.ref_id == ref_id
            ),
            None,
        )

    def outgoing(
        self,
        node_id: str,
        *,
        relation: EdgeRelation | None = None,
    ) -> tuple[GraphEdge, ...]:
        edges = self._outgoing_edges.get(node_id, ())
        return tuple(
            sorted(
                (
                    edge
                    for edge in edges
                    if relation is None or edge.relation == relation
                ),
                key=lambda edge: (edge.created_at, edge.edge_id),
            )
        )

    def incoming(
        self,
        node_id: str,
        *,
        relation: EdgeRelation | None = None,
    ) -> tuple[GraphEdge, ...]:
        edges = self._incoming_edges.get(node_id, ())
        return tuple(
            sorted(
                (
                    edge
                    for edge in edges
                    if relation is None or edge.relation == relation
                ),
                key=lambda edge: (edge.created_at, edge.edge_id),
            )
        )
