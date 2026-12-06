import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from console.backend.runs import finding_verification, native_coverage
from tests.console import test_product
def export(root: Path, run_id: str, *, status="step_limit", extra=None, post_run=None) -> Path:
    folder = root / "agent-runs" / run_id
    folder.mkdir(parents=True)
    report = {"task_id": 1, "status": status, "findings": [], "run_dir": run_id,
              "actions": [{"action_key": "a1", "status": "filtered", "status_code": 200},
                          {"action_key": "a2", "status": "filtered", "status_code": 404},
                          {"action_key": "a3", "status": "filter_failed", "status_code": 401}],
              "open_goals": ["Assess the application"], **(extra or {})}
    data = json.dumps(report).encode()
    (folder / "report.json").write_bytes(data)
    (folder / "run.json").write_text(json.dumps({"task_id": 1, "artifacts": [
        {"name": "report.json", "sha256": hashlib.sha256(data).hexdigest()}]}))
    if post_run is not None:
        (folder / "verification-gateway.json").write_text(json.dumps(post_run), encoding="utf-8")
    return folder


class Coverage(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_a_step_limit_run_reports_what_was_not_checked_and_never_a_reached_goal(self):
        folder = export(self.root, "cov-1", extra={"intent_counts": {"done": 6, "blocked": 2, "open": 2}})
        coverage = native_coverage.read(folder)
        self.assertEqual((coverage["lifecycle"], coverage["termination_reason"]), ("step_limit", "step_limit"))
        self.assertIsNone(coverage["goal"]["reached"])
        self.assertEqual(coverage["not_checked"], {"open_goals": 1, "open_work": 2, "blocked_work": 2})
        self.assertEqual(coverage["actions"], {"total": 3, "by_status": {"filtered": 2, "filter_failed": 1}})
        text = " ".join(coverage["limitations"])
        for expected in ("step limit", "3 action", "1 objective", "4 planned work", "1 response"):
            self.assertIn(expected, text)

    def test_a_finished_run_has_no_termination_reason_but_its_goal_is_still_not_claimed(self):
        coverage = native_coverage.read(export(self.root, "cov-2", status="done", extra={"open_goals": []}))
        self.assertEqual((coverage["lifecycle"], coverage["termination_reason"]), ("finished", None))
        self.assertIsNone(coverage["goal"]["reached"])

    def test_an_idle_run_says_the_planner_ran_out_and_the_objective_was_not_proven(self):
        coverage = native_coverage.read(export(self.root, "cov-idle", status="waiting"))
        self.assertEqual((coverage["lifecycle"], coverage["termination_reason"]), ("idle", "waiting"))
        self.assertIsNone(coverage["goal"]["reached"])
        self.assertIn("nothing more to propose", " ".join(coverage["limitations"]))

    def test_unknown_counts_stay_unknown_not_zero(self):
        coverage = native_coverage.read(export(self.root, "cov-3", extra={"open_goals": None}))
        self.assertEqual(coverage["not_checked"], {"open_goals": None, "open_work": None, "blocked_work": None})

    def test_a_folder_that_is_not_an_agent_report_has_no_coverage(self):
        (self.root / "empty").mkdir()
        self.assertIsNone(native_coverage.read(self.root / "empty"))


POST_RUN = {"stage": "post_run_gateway", "verified_at": "2026-12-01T11:00:00+00:00", "run_id": "x",
            "gateway": {"manifest_verified": True, "manifest_run_id": "x", "event_count": 3, "events_sha256": "a" * 64,
                        "session_state": "stopped"},
            "correlation": {"status": "completed", "declared_action_count": 2, "observed_event_count": 3, "matched_count": 2,
                            "unmatched_declared_count": 0, "unexpected_observed_count": 1, "mismatch_count": 0},
            "metrics": {"total": 1, "verified": 1, "refuted": 0, "inconclusive": 0, "error": 0},
            "results": [{"legacy_status": "confirmed",
                         "finding": {"name": "Metrics exposed", "evidence_refs": ["a" * 64]},
                         "verdict": {"verdict": "verified", "evidence_provenance": "independent_confirmed"}, "error": None}]}


class PostRunView(TestCase):
    def test_a_post_run_verdict_is_shown_but_is_still_not_a_confirmation(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = export(Path(temp), "pr-1", post_run=POST_RUN)
            view = finding_verification.read(folder)
        post = view["post_run"]
        self.assertFalse(view["counts_as_confirmed"])
        self.assertTrue(post["independent_evidence"])
        self.assertEqual(post["findings"][0]["verification_state"], "verified")
        self.assertEqual(post["correlation"]["matched_count"], 2)
        self.assertEqual(post["correlation"]["unexpected_observed_count"], 1)

    def test_independence_requires_the_manifest_to_have_checked_out(self):
        unverified = {**POST_RUN, "gateway": {**POST_RUN["gateway"], "manifest_verified": False}}
        for gateway in (unverified["gateway"], {}, {"manifest_verified": "true"}):
            with self.subTest(gateway), tempfile.TemporaryDirectory() as temp:
                folder = export(Path(temp), "pr-2", post_run={**POST_RUN, "gateway": gateway})
                self.assertFalse(finding_verification.read(folder)["post_run"]["independent_evidence"])

    def test_duplicate_observations_are_kept_and_counted_once_in_the_merged_view(self):
        finding = {"name": "Exposed .env", "endpoint_key": "http://127.0.0.1:18082/.env", "evidence_refs": ["d5" * 32],
                   "claim": {"claim_type": "exposure_signature", "parameters": {"signature": "dotenv_file"}}}
        verdict = {"verdict": "verified", "evidence_provenance": "independent_confirmed", "cwe_id": "CWE-538"}
        results = [{"legacy_status": "confirmed", "finding": {**finding, "name": name}, "verdict": verdict, "error": None}
                   for name in ("Exposed .env", "Exposed .env with secrets")]
        with tempfile.TemporaryDirectory() as temp:
            folder = export(Path(temp), "pr-dup", post_run={**POST_RUN, "results": results})
            post = finding_verification.read(folder)["post_run"]
        self.assertEqual(len(post["findings"]), 2)          # both observations are still there
        self.assertEqual(post["counts"], {"observations": 2, "unique": 1, "by_state": {"verified": 1}})
        self.assertEqual(post["unique_findings"][0]["observation_indexes"], [0, 1])

    def test_the_closure_state_is_shown_exactly_as_stored(self):
        closure = {"run_id": "x", "ending": "failed", "evidence_scope": "partial_run_ended_early",
                   "seal": {"status": "failed", "error": "OSError"},
                   "verification": {"status": "not_attempted", "reason": "seal_failed"}}
        with tempfile.TemporaryDirectory() as temp:
            folder = export(Path(temp), "pr-closure")
            (folder / "gateway-closure.json").write_text(json.dumps(closure))
            self.assertEqual(finding_verification.read(folder)["closure"], closure)
            self.assertIsNone(finding_verification.read(export(Path(temp), "pr-no-closure"))["closure"])

    def test_no_post_run_file_means_none(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNone(finding_verification.read(export(Path(temp), "pr-3"))["post_run"])

    def test_a_corrupt_post_run_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = export(Path(temp), "pr-4")
            (folder / "verification-gateway.json").write_text("{nope")
            self.assertIsNone(finding_verification.read(folder)["post_run"])


class Api(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def test_report_and_verification_endpoints_carry_the_coverage_and_the_post_run_stage(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            export(Path(temp), "api-cov", post_run=POST_RUN)
            self.client.post("/api/product/imports/api-cov").raise_for_status()
            derived = self.client.get("/api/runs/api-cov/report").json()["derived"]
            self.assertEqual(derived["coverage"]["lifecycle"], "step_limit")
            self.assertIsNone(derived["coverage"]["goal"]["reached"])
            self.assertTrue(derived["finding_verification"]["post_run"]["independent_evidence"])
            summary = self.client.get("/api/runs/api-cov/summary").json()
            self.assertEqual((summary["status"], summary["termination_reason"], summary["goal_success"]),
                             ("completed", "step_limit", None))
            verification = self.client.get("/api/runs/api-cov/finding-verification").json()
            self.assertFalse(verification["counts_as_confirmed"])

    def test_a_step_limit_run_is_not_counted_as_an_evaluated_or_successful_run(self):
        from console.backend.security.overview import run_outcome
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            export(Path(temp), "api-outcome")
            self.client.post("/api/product/imports/api-outcome").raise_for_status()
            summary = self.client.get("/api/runs/api-outcome/summary").json()
        self.assertEqual(run_outcome(summary), "unmeasured")
