import hashlib
import json
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from console.backend.runs import finding_verification
from tests.console import test_product
DIGEST = "a" * 64


def result(name, verdict, *, refs=(DIGEST,), error=None):
    return {"legacy_status": "confirmed",
            "finding": {"name": name, "severity": "medium", "endpoint_key": "endpoint:http://t/x",
                        "evidence_refs": list(refs)},
            "verdict": verdict, "error": error}


def write_shadow(folder: Path, results) -> None:
    (folder / "verification-shadow.json").write_text(json.dumps({
        "mode": "shadow", "metrics": {"total": len(results), "verified": 1, "llm_calls": 0},
        "results": results}), encoding="utf-8")


class Reader(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_no_file_gives_an_empty_view_that_confirms_nothing(self):
        view = finding_verification.read(self.root)
        self.assertEqual((view["mode"], view["findings"], view["counts_as_confirmed"]), (None, [], False))

    def test_evidence_alone_is_not_verification(self):
        write_shadow(self.root, [result("no verdict", None, error="shadow verifier failed")])
        (row,) = finding_verification.read(self.root)["findings"]
        self.assertTrue(row["evidence_present"])
        self.assertEqual(row["verification_state"], "not_verified")
        self.assertEqual(row["error"], "shadow verifier failed")

    def test_verdict_comes_from_the_verifier_only(self):
        write_shadow(self.root, [result("a", {"verdict": "verified"}), result("b", {"verdict": "refuted"}),
                                 result("c", {"verdict": "inconclusive"}), result("d", {"verdict": "bogus"}),
                                 result("e", {"verdict": "verified"}, refs=())])
        states = {row["name"]: row["verification_state"] for row in finding_verification.read(self.root)["findings"]}
        self.assertEqual(states, {"a": "verified", "b": "refuted", "c": "inconclusive", "d": "not_verified",
                                  "e": "verified"})

    def test_a_verified_shadow_verdict_never_counts_as_confirmed(self):
        write_shadow(self.root, [result("a", {"verdict": "verified"})])
        view = finding_verification.read(self.root)
        self.assertEqual((view["mode"], view["counts_as_confirmed"]), ("shadow", False))
        self.assertEqual(view["findings"][0]["legacy_status"], "confirmed")  # the Agent's own label, kept apart

    def test_verdict_is_passed_through_unchanged(self):
        verdict = {"verdict": "inconclusive", "verification_level": "none", "reasons": ["gateway missing"]}
        write_shadow(self.root, [result("a", verdict)])
        self.assertEqual(finding_verification.read(self.root)["findings"][0]["verdict"], verdict)

    def test_corrupt_oversized_or_wrong_shaped_files_are_ignored(self):
        (self.root / "verification-shadow.json").write_text("{not json")
        self.assertEqual(finding_verification.read(self.root)["findings"], [])
        (self.root / "verification-shadow.json").write_text(json.dumps({"mode": "shadow", "results": ["x", 3, None]}))
        self.assertEqual(finding_verification.read(self.root)["findings"], [])
        with patch.object(finding_verification, "MAX_BYTES", 5):
            (self.root / "verification-shadow.json").write_text(json.dumps({"mode": "shadow", "results": []}))
            self.assertIsNone(finding_verification.read(self.root)["mode"])


class Api(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)

    def test_endpoint_and_report_expose_shadow_results_without_confirming_them(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            folder = Path(temp) / "agent-runs" / "verif-fixture"
            folder.mkdir(parents=True)
            report = json.dumps({"task_id": 1, "status": "done", "actions": [], "findings": [],
                                 "run_dir": "verif-fixture"}).encode()
            (folder / "report.json").write_bytes(report)
            write_shadow(folder, [result("Exposed metrics", {"verdict": "verified"})])
            (folder / "run.json").write_text(json.dumps({"task_id": 1, "artifacts": [
                {"name": "report.json", "sha256": hashlib.sha256(report).hexdigest()}]}))
            self.client.post("/api/product/imports/verif-fixture").raise_for_status()

            data = self.client.get("/api/runs/verif-fixture/finding-verification").json()
            self.assertEqual(data["mode"], "shadow")
            self.assertFalse(data["counts_as_confirmed"])
            self.assertEqual(data["findings"][0]["verification_state"], "verified")
            self.assertIn("gateway_manifest", data)

            derived = self.client.get("/api/runs/verif-fixture/report").json()["derived"]
            self.assertFalse(derived["finding_verification"]["counts_as_confirmed"])
            # Nothing was accepted by a person, so the Run is not a confirmed assessment.
            self.assertNotEqual((derived["assessment"] or {}).get("review_status"), "accepted")

    def test_run_without_verifier_output_still_serves_the_endpoint(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            agent = Path(temp) / "agent" / "verif-none"
            agent.mkdir(parents=True)
            (agent / "result.json").write_text('{"status":"completed"}')
            self.client.post("/api/product/imports/verif-none").raise_for_status()
            data = self.client.get("/api/runs/verif-none/finding-verification").json()
            self.assertEqual((data["mode"], data["findings"]), (None, []))


class LocalRunLayout(TestCase):
    """A Run this Console ran keeps the Agent's verification files inside agent/runs/<id>/, not at the top of the archive."""

    def test_both_files_are_found_in_the_agents_run_folder(self):
        import json
        import tempfile
        from pathlib import Path

        from console.backend.runs import finding_verification

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "agent" / "runs" / ("ab" * 16)
            folder.mkdir(parents=True)
            finding = {"name": "Metrics exposed", "endpoint_key": "k", "evidence_refs": ["e" * 64]}
            (folder / "verification-shadow.json").write_text(json.dumps({"mode": "shadow", "metrics": {"total": 1}, "results": [
                {"finding": finding, "verdict": {"verdict": "inconclusive"}}]}), encoding="utf-8")
            (folder / "verification-gateway.json").write_text(json.dumps({"stage": "post_run_gateway", "gateway": {
                "manifest_verified": True}, "metrics": {"verified": 1}, "results": [
                {"finding": finding, "verdict": {"verdict": "verified"}}]}), encoding="utf-8")
            view = finding_verification.read(root)
            self.assertEqual(view["metrics"], {"total": 1})
            self.assertEqual(len(view["findings"]), 1)
            self.assertTrue(view["post_run"]["independent_evidence"])
            self.assertEqual(view["post_run"]["findings"][0]["verification_state"], "verified")
