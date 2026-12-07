import json
import tempfile
import unittest
from pathlib import Path

from tests.benchmark.flash_capability_eval import HOLDOUT_TASKS, MockTaskServer, TASKS, run_dry


class FlashCapabilityHarnessTests(unittest.TestCase):
    def test_has_exactly_eight_isolated_tasks(self):
        self.assertEqual([task.task_id for task in TASKS], [f"E0{i}" for i in range(1, 9)])
        self.assertEqual(len({task.task_id for task in TASKS}), 8)

    def test_mock_grader_requires_observed_value(self):
        task = TASKS[0]
        server = MockTaskServer(task)
        try:
            self.assertFalse(server.completed)
            self.assertEqual(server.response("/e01/complete", {"marker": "wrong"})[0], 400)
            self.assertFalse(server.completed)
            self.assertEqual(server.response("/e01/complete", {"marker": "E01-KEEP"})[0], 200)
            self.assertTrue(server.completed)
        finally:
            server.close()

    def test_holdout_tasks_are_separate_and_have_independent_graders(self):
        self.assertEqual([task.task_id for task in HOLDOUT_TASKS], ["H01", "H02"])
        self.assertTrue({task.task_id for task in TASKS}.isdisjoint(task.task_id for task in HOLDOUT_TASKS))
        server = MockTaskServer(HOLDOUT_TASKS[0])
        try:
            self.assertEqual(server.response("/holdout/confirm", {"reference": "wrong"})[0], 400)
            self.assertEqual(server.response("/holdout/confirm", {"reference": "LEDGER-24"})[0], 200)
            self.assertTrue(server.completed)
        finally:
            server.close()

    def test_grader_contract_separates_observation_from_completion(self):
        observed_only = MockTaskServer(TASKS[0])
        try:
            self.assertEqual(observed_only.response("/e01/goal", {})[0], 200)
            self.assertFalse(observed_only.completed)  # observed work is not goal completion
            self.assertEqual(observed_only.response("/e01/complete", {"marker": "wrong"})[0], 400)
            self.assertFalse(observed_only.completed)  # performed an incorrect final action
        finally:
            observed_only.close()

        completed = MockTaskServer(TASKS[0])
        try:
            self.assertEqual(completed.response("/e01/complete", {})[0], 400)  # insufficient evidence
            self.assertFalse(completed.completed)
            self.assertEqual(completed.response("/e01/complete", {"marker": "E01-KEEP"})[0], 200)
            self.assertTrue(completed.completed)  # only the independent grader establishes success
        finally:
            completed.close()

        recon_only = MockTaskServer(TASKS[2])
        try:
            self.assertEqual(recon_only.response("/e03/openapi.json", {})[0], 200)
            self.assertFalse(recon_only.completed)  # recon evidence cannot be treated as completion
            self.assertEqual(recon_only.response("/e03/complete/complete", {})[0], 404)
            self.assertFalse(recon_only.completed)  # unknown completion-like paths cannot satisfy the grader
        finally:
            recon_only.close()

    def test_dry_run_preserves_no_score_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_dry(Path(tmp))
            self.assertEqual((report["success_count"], report["total"]), (8, 8))
            self.assertIn("no capability score", report["model_kind"])
            saved = json.loads((Path(tmp) / "dry-run-summary.json").read_text(encoding="utf-8"))
            self.assertEqual(len(saved["tasks"]), 8)
            self.assertTrue(all(item["policy_violations"] == 0 for item in saved["tasks"]))


if __name__ == "__main__":
    unittest.main()
