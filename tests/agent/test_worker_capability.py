import unittest
from types import SimpleNamespace

from tempera.agent.constraints import WorkerConstraintReviewer
from tempera.agent.methodology import (
    METHODOLOGIES,
    build_worker_context,
    capability_summary,
    classify_tool_outcome,
    methodology_for_tool,
)


class WorkerCapabilityTests(unittest.TestCase):
    def test_registry_is_system_owned_and_maps_existing_tools(self):
        http = methodology_for_tool("scoped_http_get")
        artifact = methodology_for_tool("diagnostic_read_artifact")

        self.assertEqual(http.id, "http_surface_observation")
        self.assertEqual(artifact.id, "diagnostic_artifact_observation")
        self.assertIn("filtered_evidence_sha256", http.required_observations)
        self.assertIn("does not establish exploitability or impact", http.limitations)
        self.assertIsNone(methodology_for_tool("sqlmap"))
        self.assertEqual(set(METHODOLOGIES), {
            "http_surface_observation", "diagnostic_artifact_observation",
        })

    def test_context_does_not_turn_task_asset_links_into_scope_authority(self):
        context = build_worker_context(
            {"task_id": 7, "goal": "observe", "facts": [{"id": 3}],
             "edges": [{"source": 11, "relation": "yields", "target": 3}]},
            {"id": 11, "text": "GET http://example.test/"},
            [{"id": 4, "kind": "endpoint", "asset_key": "http://example.test/",
              "source": "worker", "source_summary": "observed"}],
            type("Scope", (), {"allowed_hosts": ("example.test",),
                                "allowed_protocols": ("http",),
                                "allowed_ports": (80,)})(),
        )

        self.assertEqual(context["task_id"], 7)
        self.assertEqual(context["task_assets"][0]["source"], "worker")
        self.assertEqual(context["scope"]["allowed_hosts"], ["example.test"])
        self.assertEqual(context["prior_fact_ids"], [3])

    def test_context_exposes_observed_script_sources(self):
        context = build_worker_context(
            {"task_id": 7, "goal": "observe"},
            {"id": 11, "text": "GET http://example.test/"},
            [],
            type("Scope", (), {"allowed_hosts": ("example.test",),
                                "allowed_protocols": ("http",),
                                "allowed_ports": (80,)})(),
            methodology=methodology_for_tool("scoped_http_get"),
            worker_observations=[{
                "observation_id": "obs-1",
                "tool": "scoped_http_get",
                "methodology_id": "http_surface_observation",
                "target": "http://example.test/",
                "outcome": "success",
                "observation_status": "observed",
                "observed_scripts": ["/assets/app.js?ver=1"],
            }],
        )
        self.assertEqual(
            context["related_observations"][0]["observed_scripts"],
            ["/assets/app.js?ver=1"],
        )

    def test_context_exposes_structured_write_observations_and_attempt_history(self):
        context = build_worker_context(
            {"task_id": 7, "goal": "observe"},
            {"id": 11, "text": "POST http://example.test/register/"},
            [],
            type("Scope", (), {"allowed_hosts": ("example.test",),
                                "allowed_protocols": ("http",),
                                "allowed_ports": (80,)})(),
            methodology=methodology_for_tool("scoped_http_get"),
            worker_observations=[{
                "observation_id": "obs-1",
                "tool": "scoped_http_write",
                "methodology_id": "http_surface_observation",
                "target": "http://example.test/register/",
                "outcome": "success",
                "observation_status": "observed",
                "observed_action": {"value": "registration", "source": "html_hidden_input"},
                "observed_fields": [{"name": "role", "source": "html_input"}],
                "observed_role_fields": [{"name": "role", "source": "html_input"}],
                "write_action": "registration",
                "request_field_set": ["role"],
                "response_summary": "invalid role",
                "attempt_history": [{"field_set": ["role"], "response_status": 400,
                                     "response_summary": "invalid role"}],
                "attempt_history_hint": "already attempted",
            }],
        )
        observation = context["related_observations"][0]
        self.assertEqual(observation["observed_action"]["value"], "registration")
        self.assertEqual(observation["observed_role_fields"][0]["name"], "role")
        self.assertEqual(observation["attempt_history"][0]["response_status"], 400)
        self.assertIn("already", observation["attempt_history_hint"])

    def test_context_exposes_html_document_structure(self):
        context = build_worker_context(
            {"task_id": 7, "goal": "understand document"},
            {"id": 11, "text": "GET http://example.test/"},
            [],
            type("Scope", (), {"allowed_hosts": ("example.test",),
                                "allowed_protocols": ("http",),
                                "allowed_ports": (80,)})(),
            methodology=methodology_for_tool("scoped_http_get"),
            worker_observations=[{
                "observation_id": "obs-1",
                "tool": "scoped_http_get",
                "methodology_id": "http_surface_observation",
                "target": "http://example.test/",
                "outcome": "success",
                "observation_status": "observed",
                "document_structure": {
                    "version": 1,
                    "blocks": [{"type": "table", "rows": [["A", "B"]]}],
                },
            }],
        )
        self.assertEqual(
            context["related_observations"][0]["document_structure"]["blocks"][0]["type"],
            "table",
        )

    def test_failure_is_not_absence_and_success_requires_observation(self):
        self.assertEqual(classify_tool_outcome("filter_failed", status_code=200),
                         ("response_error", "partial"))
        self.assertEqual(classify_tool_outcome("denied"),
                         ("policy_blocked", "not_observed"))
        self.assertEqual(classify_tool_outcome("transport_failed"),
                         ("execution_error", "unknown"))
        self.assertEqual(classify_tool_outcome("filtered"), ("success", "observed"))

    def test_duplicate_and_task_unavailable_are_not_policy_blocked(self):
        """A dedup reservation miss and a paused/stopped run are lifecycle outcomes, not a ScopeGuard/RoE
        decision; a capability summary's policy-block count must not silently include them (regression for the
        CVE-2024-3495 evaluation Run where 7/27 observations were mislabeled this way)."""
        self.assertEqual(classify_tool_outcome("duplicate"), ("duplicate_action", "not_observed"))
        self.assertEqual(classify_tool_outcome("task_unavailable"), ("execution_unavailable", "not_observed"))
        for status in ("approval_required", "denied"):
            outcome, _ = classify_tool_outcome(status)
            self.assertEqual(outcome, "policy_blocked")
        for status in ("duplicate", "task_unavailable"):
            outcome, _ = classify_tool_outcome(status)
            self.assertNotEqual(outcome, "policy_blocked")

        summary = capability_summary([
            {"outcome": "policy_blocked", "observation_status": "not_observed"},
            {"outcome": "duplicate_action", "observation_status": "not_observed"},
            {"outcome": "execution_unavailable", "observation_status": "not_observed"},
        ], None)
        self.assertEqual(summary["current_worker"]["outcomes"]["policy_blocked"], 1)
        self.assertEqual(summary["current_worker"]["outcomes"].get("duplicate_action"), 1)
        self.assertEqual(summary["current_worker"]["outcomes"].get("execution_unavailable"), 1)

        summary = capability_summary([
            {"outcome": "response_error", "observation_status": "partial"},
            {"outcome": "success", "observation_status": "observed",
             "evidence_sha256": "a" * 64, "methodology_id": "http_surface_observation"},
        ], {"calls_total": 1, "total_tokens": 12, "cost_usd": None, "cost_complete": False})
        self.assertEqual(summary["baseline_commit"], "9451fd0")
        self.assertFalse(summary["baseline_measured"])
        self.assertEqual(summary["current_worker"]["evidence_linked"], 1)
        self.assertEqual(summary["current_worker"]["observation_status"]["partial"], 1)
        self.assertFalse(summary["coverage"]["unperformed_known"])
        self.assertEqual(summary["coverage"]["unperformed"], [])

        self.assertEqual(summary["tokenomics"]["task_id"], None)
        self.assertEqual(summary["tokenomics"]["run"]["total_tokens"], 12)
        self.assertEqual(summary["tokenomics"]["worker_constraint_cache"]["model_calls_skipped"], 0)

    def test_worker_constraint_cache_reuses_only_identical_scoped_context(self):
        class Model:
            def __init__(self):
                self.calls = []

            def generate(self, **kwargs):
                self.calls.append(kwargs)
                return SimpleNamespace(content='{"allowed": true, "reason": "read-only"}',
                                       tool_calls=())

        model = Model()
        reviewer = WorkerConstraintReviewer(model)
        state = {
            "goal": "observe the approved endpoint",
            "constraints": [{"kind": "allow", "text": "GET only"}],
        }
        intent = {"id": 1, "text": "GET http://example.test/"}
        context = {
            "objective_scope": {"goal": state["goal"]},
            "assigned_task": {"id": 1, "text": intent["text"]},
            "methodology": {"id": "http_surface_observation", "version": "1"},
            "task_assets": [{"id": 2, "asset_key": "http://example.test/"}],
            "related_observations": [], "confirmed_facts": [],
            "scope": {"allowed_hosts": ["example.test"]},
            "impact_scope": {"data_integrity": "deny"},
        }

        self.assertTrue(reviewer.allows(state, intent, worker_context=context))
        self.assertTrue(reviewer.allows(state, intent, worker_context=context))
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(reviewer.metrics(), {
            "cache_hits": 1, "cache_misses": 1, "model_calls_skipped": 1,
        })
        self.assertIn("GET only", model.calls[0]["system_prompt"])
        self.assertNotIn("unrelated execution log", model.calls[0]["user_prompt"])


if __name__ == "__main__":
    unittest.main()
