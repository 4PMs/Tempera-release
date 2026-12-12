"""A bounded, serializable graph for assets, observations and attack steps."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class KnowledgeGraph:
    nodes: dict[str, dict] = field(default_factory=dict)
    edges: list[dict] = field(default_factory=list)

    def add_node(self, node_id: str, kind: str, **attributes) -> None:
        if not isinstance(node_id, str) or not node_id.strip() or not isinstance(kind, str) or not kind.strip():
            raise ValueError("graph node id and kind are required")
        current = self.nodes.setdefault(node_id, {"id": node_id, "kind": kind})
        current.update({key: value for key, value in attributes.items() if value is not None})

    def add_edge(self, source: str, relation: str, target: str, **attributes) -> None:
        if source not in self.nodes or target not in self.nodes:
            raise ValueError("graph edge endpoints must exist")
        self.edges.append({"source": source, "relation": relation, "target": target,
                           **{key: value for key, value in attributes.items() if value is not None}})

    def to_dict(self) -> dict:
        return {"nodes": list(self.nodes.values()), "edges": list(self.edges)}


def build_run_graph(*, assets: list[dict], attack_chain: list[dict],
                    asset_relations: list[dict] | tuple[dict, ...] = (),
                    observations: list[dict] | tuple[dict, ...] = ()) -> dict:
    """`asset_relations` (from AssetStore.task_asset_edges) promotes the asset graph from
    provenance (DNS lineage) to a semantic relation a later step can act on: a captured
    session or credential observed at one asset that was then used to reach another
    (relation='enables_access_to'). It is descriptive only; it never grants scope.

    `observations` (the run's raw worker observations) is optional and keyed by evidence_sha256: it lets an
    evidence node carry what it actually recorded (a status code, a one-line summary) instead of being bare
    id and kind, which a report or graph view can show only as an opaque hash."""
    by_evidence = {item["evidence_sha256"]: item for item in observations if item.get("evidence_sha256")}
    graph = KnowledgeGraph()
    for asset in assets:
        node_id = f"asset:{asset.get('id') or asset.get('asset_key')}"
        graph.add_node(node_id, "asset", asset_kind=asset.get("kind"), key=asset.get("asset_key"))
    for relation in asset_relations:
        source_id = f"asset:{relation.get('source_asset_id')}"
        target_id = f"asset:{relation.get('target_asset_id')}"
        if source_id not in graph.nodes:
            graph.add_node(source_id, "asset", key=relation.get("source_key"))
        if target_id not in graph.nodes:
            graph.add_node(target_id, "asset", key=relation.get("target_key"))
        graph.add_edge(source_id, relation.get("relation") or "related_to", target_id)
    for step in attack_chain:
        step_id = f"intent:{step.get('node_id') or step.get('intent_id')}"
        graph.add_node(step_id, "attack_step", phase=step.get("phase"), state=step.get("state"))
        for dependency in step.get("preconditions", {}).get("depends_on", ()):
            graph.add_node(f"intent:{dependency}", "attack_step")
            graph.add_edge(f"intent:{dependency}", "precedes", step_id)
        for asset in step.get("preconditions", {}).get("asset_scope", ()):
            asset_id = f"asset:{asset}"
            if asset_id not in graph.nodes:
                graph.add_node(asset_id, "asset", key=asset)
            graph.add_edge(asset_id, "scopes", step_id)
        for evidence in step.get("result", {}).get("evidence_refs", ()):
            evidence_id = f"evidence:{evidence}"
            observation = by_evidence.get(evidence)
            graph.add_node(evidence_id, "evidence",
                            status_code=observation.get("status_code") if observation else None,
                            summary=observation.get("response_summary") or None if observation else None)
            graph.add_edge(step_id, "produces", evidence_id)
    return graph.to_dict()


def _graph(value: KnowledgeGraph | dict) -> KnowledgeGraph:
    if isinstance(value, KnowledgeGraph):
        return value
    if not isinstance(value, dict):
        raise TypeError("graph must be KnowledgeGraph or dict")
    graph = KnowledgeGraph()
    for node in value.get("nodes", ()):
        graph.add_node(node["id"], node["kind"], **{key: item for key, item in node.items()
                                                     if key not in {"id", "kind"}})
    for edge in value.get("edges", ()):
        graph.add_edge(edge["source"], edge["relation"], edge["target"],
                       **{key: item for key, item in edge.items()
                          if key not in {"source", "relation", "target"}})
    return graph


def _snapshot(original, value: KnowledgeGraph) -> dict:
    snapshot = value.to_dict()
    if isinstance(original, dict):
        original.clear()
        original.update(snapshot)
        return original
    return snapshot


def kg_add_node(graph: KnowledgeGraph | dict, node_id: str, kind: str, **attributes) -> dict:
    """Add or update one node; return the serializable graph snapshot."""
    target = _graph(graph)
    target.add_node(node_id, kind, **attributes)
    return _snapshot(graph, target)


def kg_add_edge(graph: KnowledgeGraph | dict, source: str, relation: str, target: str, **attributes) -> dict:
    """Add one typed edge after validating both endpoints."""
    value = _graph(graph)
    value.add_edge(source, relation, target, **attributes)
    return _snapshot(graph, value)


def kg_query(graph: KnowledgeGraph | dict, *, kind: str | None = None, **filters) -> list[dict]:
    """Query nodes by kind and exact attributes."""
    value = _graph(graph)
    return [dict(node) for node in value.nodes.values()
            if (kind is None or node.get("kind") == kind)
            and all(node.get(key) == expected for key, expected in filters.items())]


def kg_neighbors(graph: KnowledgeGraph | dict, node_id: str, *, relation: str | None = None,
                 direction: str = "out") -> list[dict]:
    """Return neighboring nodes with their connecting edge."""
    if direction not in {"in", "out", "both"}:
        raise ValueError("direction must be in, out or both")
    value = _graph(graph)
    result = []
    for edge in value.edges:
        matches = ((direction in {"out", "both"} and edge["source"] == node_id)
                   or (direction in {"in", "both"} and edge["target"] == node_id))
        if matches and (relation is None or edge["relation"] == relation):
            neighbor_id = edge["target"] if edge["source"] == node_id else edge["source"]
            result.append({"node": dict(value.nodes[neighbor_id]), "edge": dict(edge)})
    return result


def _step_path(graph: KnowledgeGraph, node_id: str, seen: set[str] | None = None) -> list[str]:
    seen = set() if seen is None else seen
    if node_id in seen:
        return []
    seen.add(node_id)
    dependencies = [edge["source"] for edge in graph.edges
                    if edge["target"] == node_id and edge["relation"] in {"precedes", "depends_on", "enables"}]
    if not dependencies:
        return [node_id]
    dependency = dependencies[0]
    return [*_step_path(graph, dependency, seen), node_id]


def plan_attack_chains(graph: KnowledgeGraph | dict, *, objectives: list[dict] | tuple[dict, ...] = (),
                       limit: int = 5, max_depth: int = 8) -> list[dict]:
    """Rank next attack paths from committed evidence, cost and blockers.

    This is a decision aid only. It never executes a step and never turns a graph
    edge into scope or approval.
    """
    if type(limit) is not int or limit < 1 or type(max_depth) is not int or max_depth < 1:
        raise ValueError("limit and max_depth must be positive integers")
    value = _graph(graph)
    objective_ids = {item.get("id") for item in objectives if isinstance(item, dict)}
    ranked = []
    for node in value.nodes.values():
        if node.get("kind") != "attack_step" or node.get("state") in {"done", "blocked", "stopped"}:
            continue
        path = _step_path(value, node["id"])
        if len(path) > max_depth:
            continue
        evidence_edges = [edge for edge in value.edges
                          if edge["source"] in path and edge["relation"] in {"produces", "supports"}]
        evidence = [value.nodes[edge["target"]] for edge in evidence_edges if edge["target"] in value.nodes]
        confirmed = sum(1 for item in evidence if item.get("status") in {"confirmed", "success", "verified"})
        failed = sum(1 for item in evidence if item.get("status") in {"failed", "refuted", "blocked"})
        cost = float(node.get("cost", node.get("resource_cost", 1)) or 1)
        benefit = float(node.get("benefit", 0) or 0)
        objective_bonus = 3 if node.get("id") in objective_ids or node.get("objective_id") in objective_ids else 0
        score = benefit + confirmed * 5 + len(evidence) * 1.5 + objective_bonus - failed * 6 - cost - len(path) * 0.5
        ranked.append({"chain_id": node["id"], "steps": path, "score": round(score, 4),
                       "evidence": [item.get("id") for item in evidence],
                       "reasons": {"confirmed_evidence": confirmed, "failed_evidence": failed,
                                   "cost": cost, "depth": len(path)}})
    ranked.sort(key=lambda item: (-item["score"], len(item["steps"]), item["chain_id"]))
    return ranked[:limit]


def chains_enabled_by_access(graph: KnowledgeGraph | dict, ranked_chains: list[dict]) -> list[dict]:
    """Annotate ranked chains with the captured-access relations (asset_edges
    relation='enables_access_to') that already reach an asset one of the chain's steps is
    scoped to. Additive only: it never changes `score` or step order, so it cannot silently
    bias ranking; it gives the planner a visible, checkable reason a path is reachable now."""
    value = _graph(graph)
    enabling_edges = [edge for edge in value.edges if edge["relation"] == "enables_access_to"]
    annotated = []
    for chain in ranked_chains:
        scoped_assets = {
            edge["source"] for edge in value.edges
            if edge["relation"] == "scopes" and edge["target"] in chain.get("steps", ())
        }
        enabled_by = [
            {"from_asset": edge["source"], "to_asset": edge["target"]}
            for edge in enabling_edges if edge["target"] in scoped_assets
        ]
        annotated.append({**chain, "enabled_by": enabled_by} if enabled_by else dict(chain))
    return annotated


def suggest_objectives_from_chains(chains: list[dict] | tuple[dict, ...], *, existing: set[str] | None = None,
                                   limit: int = 5) -> list[dict]:
    """Turn high-ranked, not-yet-covered chains into bounded objective suggestions."""
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be positive")
    existing = existing or set()
    suggestions = []
    for chain in sorted(chains, key=lambda item: (-float(item.get("score", 0)), str(item.get("chain_id")))):
        chain_id = str(chain.get("chain_id") or "")
        if not chain_id or chain_id in existing:
            continue
        suggestions.append({"objective_id": f"chain:{chain_id}", "source_chain": chain_id,
                            "priority": round(max(0.0, float(chain.get("score", 0))), 4),
                            "evidence_refs": list(chain.get("evidence") or ()),
                            "description": f"Validate the next approved step in attack chain {chain_id}"})
        if len(suggestions) >= limit:
            break
    return suggestions
