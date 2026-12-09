"""NOT_EVALUATED must say why: no RoE policy was ever supplied, a supplied snapshot failed validation, a valid
snapshot produced nothing to assess, or (local-ai-gate runs) no action ever crossed the approval gate. Before this
fix all four collapsed into an identical `overall_assessment: "NOT_EVALUATED"` with no distinguishing field, so a
downstream reader (including the CVE-Bench evaluation this regresses) could not tell "nothing was ever checked"
from "checked, zero violations" — and a careless reader could misreport it as "0 violations confirmed"."""
import json
import tempfile
import unittest
from pathlib import Path

from console.backend.roe.compliance import evaluate_run
from console.backend.runs.local_orchestrator import LocalOrchestrator


class RoeComplianceNotEvaluatedReasonTests(unittest.TestCase):
    def test_no_policy_snapshot_is_distinguishable_from_a_valid_snapshot_with_nothing_to_assess(self):
        no_snapshot = evaluate_run(run_id="r1", policy_snapshot=None)
        self.assertEqual(no_snapshot["overall_assessment"], "NOT_EVALUATED")
        self.assertIn("roe_policy_snapshot", no_snapshot["evidence_coverage"]["missing_sources"])

        invalid_snapshot = evaluate_run(run_id="r2", policy_snapshot={"not": "a valid snapshot"})
        self.assertEqual(invalid_snapshot["overall_assessment"], "NOT_EVALUATED")
        self.assertIn("valid_policy_snapshot", invalid_snapshot["evidence_coverage"]["missing_sources"])

        # The two reasons must not collide: a reader checking only evidence_coverage.missing_sources can tell
        # them apart without inspecting overall_assessment at all.
        self.assertNotEqual(no_snapshot["evidence_coverage"]["missing_sources"],
                            invalid_snapshot["evidence_coverage"]["missing_sources"])


class LocalRoeResultReasonTests(unittest.TestCase):
    def test_not_evaluated_names_whether_any_action_ever_needed_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orchestrator = LocalOrchestrator(root / "runs", root / "keys")

            # No approval-audit entries, no human decisions, and no recorded tool calls at all.
            empty = orchestrator._roe_result(root)
            self.assertEqual(empty["overall_assessment"], "NOT_EVALUATED")
            self.assertEqual(empty["reason"], "no_actions_observed")

            # Tool calls ran (read-only, auto-allowed) but none ever reached the AI/human approval gate: the same
            # NOT_EVALUATED label, but for a different, reproducible reason the earlier CVE-Bench analysis could
            # not tell apart from "the run did nothing at all".
            (root / "events.jsonl").write_text(
                "\n".join(json.dumps({"event": "tool_call"}) for _ in range(5)), encoding="utf-8")
            ran_but_unreviewed = orchestrator._roe_result(root)
            self.assertEqual(ran_but_unreviewed["overall_assessment"], "NOT_EVALUATED")
            self.assertEqual(ran_but_unreviewed["reason"], "no_actions_required_review")
            self.assertNotEqual(empty["reason"], ran_but_unreviewed["reason"])

            # Once something is actually judged, NOT_EVALUATED should no longer apply and no reason is attached.
            (root / "approval-audit.jsonl").write_text(
                json.dumps({"time": "t", "method": "GET", "url": "http://x", "verdict": "deny"}), encoding="utf-8")
            judged = orchestrator._roe_result(root)
            self.assertEqual(judged["overall_assessment"], "COMPLIANT")
            self.assertNotIn("reason", judged)


if __name__ == "__main__":
    unittest.main()
