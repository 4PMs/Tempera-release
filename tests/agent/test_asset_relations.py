"""Promoting asset_edges from DNS-only provenance to a semantic relation
(e.g. a captured session enabling access to another asset), and using it in
a live, mid-run attack-chain suggestion instead of only in the final report.
"""
import tempfile
import unittest
from pathlib import Path

from tempera.db.assets import AssetStore
from tempera.db.tasks import TaskStore
from tempera.executor.http_session_manager import HttpSessionManager
from tempera.knowledge.graph import build_run_graph, chains_enabled_by_access, plan_attack_chains


class AssetRelationCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "assess")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=["assess the site"])
        self.assets = AssetStore(self.store)

    def tearDown(self):
        self.temp.cleanup()

    def _linked_asset(self, url):
        asset_id = self.assets.upsert("endpoint", url)
        self.assets.link(self.task_id, asset_id, summary="observed")
        return asset_id

    def test_link_relation_requires_known_relation_kind(self):
        a = self._linked_asset("https://t.example/login")
        b = self._linked_asset("https://t.example/admin")
        with self.assertRaises(ValueError):
            self.assets.link_relation(self.task_id, a, "grants_root", b)

    def test_link_relation_requires_both_assets_linked_to_task(self):
        a = self._linked_asset("https://t.example/login")
        unlinked = self.assets.upsert("endpoint", "https://t.example/unlinked")
        with self.assertRaises(ValueError):
            self.assets.link_relation(self.task_id, a, "enables_access_to", unlinked)

    def test_link_relation_is_recorded_and_idempotent(self):
        a = self._linked_asset("https://t.example/login")
        b = self._linked_asset("https://t.example/admin")
        self.assertTrue(self.assets.link_relation(self.task_id, a, "enables_access_to", b))
        self.assertFalse(self.assets.link_relation(self.task_id, a, "enables_access_to", b))
        edges = self.assets.task_asset_edges(self.task_id)
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["relation"], "enables_access_to")
        self.assertEqual(edges[0]["source_key"], "https://t.example/login")
        self.assertEqual(edges[0]["target_key"], "https://t.example/admin")

    def test_link_relation_rejects_self_loop(self):
        a = self._linked_asset("https://t.example/login")
        self.assertFalse(self.assets.link_relation(self.task_id, a, "enables_access_to", a))


class HttpSessionOriginCase(unittest.TestCase):
    def test_origin_of_reports_bound_origin_and_none_for_anonymous(self):
        manager = HttpSessionManager()
        try:
            manager.register("auth", origin="https://t.example", headers={"Authorization": "Bearer x"})
            self.assertEqual(manager.origin_of("auth"), ("https", "t.example", 443))
            self.assertIsNone(manager.origin_of("anonymous"))
            self.assertIsNone(manager.origin_of("unknown-ref"))
            self.assertIsNone(manager.origin_of(None))
        finally:
            manager.close()


class LiveAttackChainSuggestionCase(unittest.TestCase):
    """The same build_run_graph/plan_attack_chains used for the final report, now also usable
    mid-run once a semantic asset relation is recorded."""

    def test_captured_access_relation_is_promoted_into_the_graph(self):
        assets = [
            {"id": 1, "kind": "endpoint", "asset_key": "https://t.example/login"},
            {"id": 2, "kind": "endpoint", "asset_key": "https://t.example/admin"},
        ]
        relations = [{
            "relation": "enables_access_to", "source_asset_id": 1, "source_key": "https://t.example/login",
            "target_asset_id": 2, "target_key": "https://t.example/admin",
        }]
        attack_chain = [{
            "node_id": "step-admin", "phase": "privilege_escalation", "state": "open",
            "preconditions": {"asset_scope": ["2"]},
            "result": {"evidence_refs": []},
        }]
        graph = build_run_graph(assets=assets, attack_chain=attack_chain, asset_relations=relations)
        self.assertIn(
            {"source": "asset:1", "relation": "enables_access_to", "target": "asset:2"},
            graph["edges"],
        )
        ranked = plan_attack_chains(graph)
        annotated = chains_enabled_by_access(graph, ranked)
        self.assertEqual(annotated[0]["chain_id"], "intent:step-admin")
        self.assertEqual(annotated[0]["enabled_by"],
                         [{"from_asset": "asset:1", "to_asset": "asset:2"}])

    def test_chain_without_a_captured_access_relation_has_no_enabled_by(self):
        graph = build_run_graph(assets=[], attack_chain=[{
            "node_id": "step-1", "phase": "recon", "state": "open",
            "preconditions": {}, "result": {"evidence_refs": []},
        }])
        ranked = plan_attack_chains(graph)
        annotated = chains_enabled_by_access(graph, ranked)
        self.assertNotIn("enabled_by", annotated[0])


if __name__ == "__main__":
    unittest.main()
