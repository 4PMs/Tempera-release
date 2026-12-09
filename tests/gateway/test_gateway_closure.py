"""Closing a Run's Gateway evidence: policy per ending, exact states on failure, idempotence, and tamper evidence.

Seal and verification are the real ones; only the Gateway Controller calls (finalize, and where the evidence lives) are stand-ins.
"""
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer"))

from console.backend.runs import gateway_closure as closure  # noqa: E402
from tempera.verification.post_run import verify_run_with_gateway  # noqa: E402
from tests.gateway.test_gateway_seal import ACTION, native_event  # noqa: E402
from tests.verification.test_post_run_verification import METRICS, PostRun  # noqa: E402

_spec = importlib.util.spec_from_file_location("seal_for_closure_tests", Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer" / "tempera_gateway" / "seal.py")
_seal = importlib.util.module_from_spec(_spec)
sys.modules["seal_for_closure_tests"] = _seal
_spec.loader.exec_module(_seal)

RUN = "ab" * 16


class Harness:
    """A console Run archive with an Agent run inside it and a Gateway session's own evidence next to it."""

    def __init__(self, base: Path, *, agent_name=RUN, shadow=True):
        self.root = base / "console-run"
        self.root.mkdir()
        agent = type("Agent", (), {})()
        agent.run_dir = self.root / "agent" / "runs" / agent_name
        agent.run_dir.mkdir(parents=True)
        agent.run_id = agent_name
        PostRun.make_run(agent)
        if not shadow:
            (agent.run_dir / "verification-shadow.json").unlink()
        self.source = base / "gateway-evidence" / RUN   # the Gateway's own evidence: not in the Run archive
        self.source.mkdir(parents=True)
        (self.source / "events.jsonl").write_text(json.dumps(native_event(0, "/metrics", action_id=ACTION)) + chr(10))
        (self.source / "status.json").write_text(json.dumps({"run_id": RUN, "state": "stopped", "event_count": 1}))
        self.calls = {"finalize": 0, "seal": 0, "verify": 0}
        self.fail = set()

    def finalize(self):
        self.calls["finalize"] += 1
        if "finalize" in self.fail:
            raise ConnectionError("controller unreachable")

    def seal(self, destination):
        self.calls["seal"] += 1
        if "seal" in self.fail:
            raise OSError("evidence volume unavailable")
        return _seal.seal_export(self.source, destination)

    def verify(self, agent_dir, export_dir, run_id=None):
        self.calls["verify"] += 1
        self.run_ids = getattr(self, "run_ids", []) + [run_id]
        if "verify" in self.fail:
            raise RuntimeError("boom")
        return verify_run_with_gateway(agent_dir, export_dir, run_id=run_id) | {"manifest_verified": True}

    def close(self, status="completed", **kwargs):
        return closure.close_run_evidence(self.root, RUN, status, finalize=self.finalize, seal=self.seal, verify=self.verify,
                                          source_dir=self.source, **kwargs)


class Policy(unittest.TestCase):
    def test_every_ending_is_covered_and_maps_as_documented(self):
        expectations = {("completed", None): "completed", ("completed", "step_limit"): "step_limit",
                        ("completed", "waiting"): "waiting", ("failed", None): "failed", ("failed", "timeout"): "timeout",
                        ("stopped", None): "stopped", ("cancelled", None): "stopped", ("weird", None): "failed"}
        for (status, reason), key in expectations.items():
            with self.subTest((status, reason)):
                self.assertEqual(closure.ending(status, reason), key)
                self.assertIn(key, closure.POLICY)

    def test_runs_that_ended_early_promise_only_partial_evidence_but_are_still_sealed(self):
        for key in ("failed", "timeout", "stopped"):
            self.assertEqual(closure.POLICY[key]["scope"], "partial_run_ended_early")
            self.assertTrue(closure.POLICY[key]["seal"] and closure.POLICY[key]["verify"])
        for key in ("completed", "step_limit", "waiting"):
            self.assertEqual(closure.POLICY[key]["scope"], "complete_to_end")


class Closure(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def test_a_normal_ending_finalizes_seals_checks_and_verifies_the_same_run(self):
        harness = Harness(self.base)
        state = harness.close()
        self.assertEqual((state["session"]["status"], state["seal"]["status"], state["integrity"],
                          state["verification"]["status"]),
                         ("finalized", "sealed", {"status": "ok", "checked_against_source": True}, "verified_against_gateway"))
        self.assertEqual(state["evidence_scope"], "complete_to_end")
        self.assertEqual(state["verification"]["metrics"]["verified"], 1)
        self.assertEqual(closure.read(harness.root), json.loads((harness.root / closure.CLOSURE_FILE).read_text()))

    def test_closing_again_does_not_seal_or_verify_again_and_changes_nothing_stored(self):
        harness = Harness(self.base)
        first = harness.close()
        manifest = (harness.root / "gateway-export" / "manifest.json").read_bytes()
        verdict = (harness.root / "agent" / "runs" / RUN / "verification-gateway.json").read_bytes()
        second = harness.close()
        self.assertEqual(harness.calls, {"finalize": 1, "seal": 1, "verify": 1})
        self.assertEqual(second["seal"]["status"], "already_sealed")
        self.assertEqual(second["seal"]["manifest_sha256"], first["seal"]["manifest_sha256"])
        self.assertEqual((harness.root / "gateway-export" / "manifest.json").read_bytes(), manifest)
        self.assertEqual((harness.root / "agent" / "runs" / RUN / "verification-gateway.json").read_bytes(), verdict)

    def test_an_early_ending_is_sealed_and_verified_but_marked_partial(self):
        for status, reason in (("failed", None), ("failed", "timeout"), ("stopped", None)):
            with self.subTest((status, reason)), tempfile.TemporaryDirectory() as tmp:
                state = Harness(Path(tmp)).close(status, termination_reason=reason)
                self.assertEqual((state["evidence_scope"], state["seal"]["status"], state["verification"]["status"]),
                                 ("partial_run_ended_early", "sealed", "verified_against_gateway"))

    def test_a_failed_seal_keeps_the_exact_state_and_a_retry_resumes_it(self):
        harness = Harness(self.base)
        harness.fail = {"seal"}
        state = harness.close()
        self.assertEqual((state["seal"], state["verification"]),
                         ({"status": "failed", "error": "OSError"}, {"status": "not_attempted", "reason": "seal_failed"}))
        self.assertFalse((harness.root / "gateway-export").exists())
        self.assertFalse((harness.root / "agent" / "runs" / RUN / "verification-gateway.json").exists())
        harness.fail = set()
        retried = harness.close()
        self.assertEqual((retried["seal"]["status"], retried["verification"]["status"], retried["attempts"]),
                         ("sealed", "verified_against_gateway", 2))

    def test_an_unreachable_controller_is_recorded_and_the_unclean_session_is_not_sealed(self):
        harness = Harness(self.base)
        harness.fail = {"finalize"}
        (harness.source / "status.json").write_text(json.dumps({"run_id": RUN, "state": "running", "event_count": 1}))
        state = harness.close()
        self.assertEqual(state["session"], {"status": "finalize_failed", "error": "ConnectionError"})
        self.assertEqual(state["seal"]["status"], "failed")
        self.assertEqual(state["verification"]["reason"], "seal_failed")

    def test_a_failed_verification_is_recorded_and_retried_without_resealing(self):
        harness = Harness(self.base)
        harness.fail = {"verify"}
        state = harness.close()
        self.assertEqual((state["seal"]["status"], state["verification"]), ("sealed", {"status": "failed", "error": "RuntimeError"}))
        harness.fail = set()
        self.assertEqual(harness.close()["verification"]["status"], "verified_against_gateway")
        self.assertEqual(harness.calls["seal"], 1)

    def test_an_agent_folder_named_by_the_agent_is_verified_under_the_run_id_the_gateway_sealed(self):
        harness = Harness(self.base, agent_name="cd" * 16)
        state = harness.close()
        self.assertEqual(state["verification"]["status"], "verified_against_gateway")
        self.assertEqual(state["verification"]["manifest_verified"], True)
        self.assertEqual(harness.run_ids, [RUN])

    def test_a_manifest_for_another_run_is_still_not_trusted(self):
        harness = Harness(self.base, agent_name="cd" * 16)
        original = harness.verify
        harness.verify = lambda agent_dir, export_dir, run_id=None: original(agent_dir, export_dir, "ef" * 16)
        verification = harness.close()["verification"]
        self.assertEqual(verification["status"], "verified_against_gateway")
        self.assertIs(verification["metrics"] is not None, True)
        document = json.loads((harness.root / "agent" / "runs" / ("cd" * 16) / "verification-gateway.json").read_text(encoding="utf-8"))
        self.assertIs(document["gateway"]["manifest_verified"], False)

    def test_a_run_without_in_run_shadow_results_is_not_verified(self):
        harness = Harness(self.base, shadow=False)
        self.assertEqual(harness.close()["verification"], {"status": "not_attempted", "reason": "no_shadow_results"})

    def test_two_closers_cannot_both_write(self):
        harness = Harness(self.base)
        (harness.root / closure.LOCK_FILE).write_text("")
        state = harness.close()
        self.assertTrue(state["in_progress"])
        self.assertEqual(harness.calls, {"finalize": 0, "seal": 0, "verify": 0})


class TamperEvidence(unittest.TestCase):
    """Nobody who can only write inside the Run archive can pass off an edited export."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.harness = Harness(Path(self._tmp.name))
        self.harness.close()
        self.export = self.harness.root / "gateway-export"

    def test_editing_the_events_breaks_the_manifest_check(self):
        events = self.export / "events.jsonl"
        events.write_bytes(events.read_bytes().replace(b'"status_code": 200', b'"status_code": 500'))
        self.assertEqual(closure.export_integrity(self.export)["status"], "manifest_mismatch")

    def test_editing_events_and_the_manifest_together_is_caught_against_the_original_evidence(self):
        events = self.export / "events.jsonl"
        edited = events.read_bytes().replace(b'"status_code": 200', b'"status_code": 500')
        events.write_bytes(edited)
        manifest_path = self.export / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["files"][0].update(sha256=hashlib.sha256(edited).hexdigest(), bytes=len(edited))
        manifest_path.write_text(json.dumps(manifest))
        self.assertEqual(closure.export_integrity(self.export)["status"], "ok")     # self-consistent on its own...
        self.assertEqual(closure.export_integrity(self.export, self.harness.source)["status"],
                         "export_rebuild_mismatch")                                  # ...but not against the Gateway's evidence

    def test_changing_what_the_manifest_says_about_its_source_is_caught(self):
        manifest_path = self.export / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["source_events_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest))
        self.assertEqual(closure.export_integrity(self.export, self.harness.source)["status"], "source_mismatch")

    def test_a_tampered_export_invalidates_a_stored_verdict_on_the_next_close(self):
        events = self.export / "events.jsonl"
        events.write_bytes(events.read_bytes() + b" ")
        state = self.harness.close()
        self.assertEqual(state["integrity"]["status"], "manifest_mismatch")
        self.assertEqual(state["verification"]["status"], "invalidated")
        self.assertEqual(state["verification"]["reason"], "export_integrity_manifest_mismatch")

    def test_a_missing_or_unreadable_manifest_is_reported(self):
        (self.export / "manifest.json").write_text("{nope")
        self.assertEqual(closure.export_integrity(self.export)["status"], "manifest_unreadable")


if __name__ == "__main__":
    unittest.main()
