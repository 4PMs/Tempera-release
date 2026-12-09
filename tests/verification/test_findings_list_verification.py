"""The Findings list carries what the independent verification says per CWE, next to the Console's own status, and never turns the absence of
a verification into a verdict."""
import json
import tempfile
import unittest
from pathlib import Path

from console.backend.runs import finding_verification


def shadow(folder: Path, rows):
    (folder / "verification-shadow.json").write_text(json.dumps({"mode": "shadow", "results": [
        {"legacy_status": "confirmed",
         "finding": {"name": name, "severity": "high", "endpoint_key": f"endpoint:http://t/{name}", "evidence_refs": ["a" * 64],
                     "claim": {"type": "http_status", "status_code": 200}},
         "verdict": ({"verdict": state, "cwe_id": cwe} if state else None), "error": None if state else "failed"}
        for name, cwe, state in rows]}), encoding="utf-8")


class Summarize(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.roots = {}
        for name in ("run-a", "run-b", "run-c"):
            (self.root / name).mkdir()
            self.roots[name] = self.root / name

    def test_counts_are_the_verifiers_states_for_that_cwe_only(self):
        # b2 has no verdict, and the CWE is recorded in the verdict only: it cannot be placed under any CWE row, and is not invented into one
        shadow(self.roots["run-a"], [("a1", "CWE-306", "verified"), ("a2", "CWE-89", "refuted")])
        shadow(self.roots["run-b"], [("b1", "CWE-306", "inconclusive"), ("b2", "CWE-306", None)])
        result = finding_verification.summarize("CWE-306", ["run-a", "run-b", "run-c"], self.roots)
        self.assertEqual(result, {"findings": 2, "verified": 1, "refuted": 0, "inconclusive": 1, "not_verified": 0, "runs": 3, "with_results": 2})

    def test_a_cwe_nobody_verified_is_no_verdict(self):
        shadow(self.roots["run-a"], [("a1", "CWE-89", "refuted")])
        result = finding_verification.summarize("CWE-306", ["run-a", "run-c"], self.roots)
        self.assertEqual((result["findings"], result["refuted"], result["with_results"], result["runs"]), (0, 0, 0, 2))

    def test_unknown_runs_and_repeats_are_not_counted(self):
        shadow(self.roots["run-a"], [("a1", "CWE-306", "verified")])
        result = finding_verification.summarize("CWE-306", ["run-a", "run-a", "gone"], self.roots)
        self.assertEqual((result["findings"], result["runs"]), (1, 1))

    def test_an_unreadable_verdict_state_is_not_verified(self):
        shadow(self.roots["run-a"], [("a1", "CWE-306", "bogus")])
        self.assertEqual(finding_verification.summarize("CWE-306", ["run-a"], self.roots)["not_verified"], 1)


if __name__ == "__main__":
    unittest.main()
