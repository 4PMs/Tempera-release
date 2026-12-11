import json
import unittest

from fastapi.testclient import TestClient

from console.backend.mobile_report import build_mobile_report
from tests.roe.test_run_contract_preview import load_app

# The shape the Runner wrote for owasp.mstg.uncrackable1 on a real Android 16 emulator.
RESULT = {"mobile_assessment": {
    "status": "completed",
    "requested_checks": ["backup_config", "debuggable", "exported_components", "permissions", "target_sdk", "static_code", "runtime_state"],
    "application": {
        "device": {"reference": "android-04ab3fc382bfb33e", "platform": "android"},
        "package_name": "owasp.mstg.uncrackable1", "version_name": "1.0", "min_sdk": 19, "target_sdk": 28,
        "allow_backup": True, "debuggable": None, "exported_components": [], "requested_permissions": [],
        "apk_sha256": "1da8bf57d266109f9a07c01bf7111a1975ce01f190b9d914bcd3ae3dbef96f21",
    },
    "static_signals": [
        {"id": "mobile-static-root_tamper_detection", "category": "root_tamper_detection", "summary": "root", "evidence_count": 4},
        {"id": "mobile-static-secret_handling", "category": "secret_handling", "summary": "secret", "evidence_count": 4},
    ],
    "runtime_observation": {"launch_requested": True, "foreground_observed": True, "status": "observed"},
    "screen_captures": [],
    "review_candidates": [
        {"id": "mobile-allow-backup-review", "title": "backup", "status": "review_required", "rationale": "r", "recheck_available": True},
        {"id": "mobile-client-side-secret-guard-review", "title": "guard", "status": "review_required", "rationale": "r", "recheck_available": False},
    ],
    "verification": {"candidate_id": "mobile-client-side-secret-guard-review", "status": "inconclusive",
                     "vulnerability_verdict": "inconclusive", "reason": "x", "missing_evidence": ["independent Gateway Safe Proof"]},
}}


class MobileReport(unittest.TestCase):
    def test_a_run_without_a_mobile_result_has_no_report(self):
        self.assertIsNone(build_mobile_report({"findings": []}))
        self.assertIsNone(build_mobile_report(None))

    def test_manifest_values_are_rated_like_a_static_analysis_report(self):
        report = build_mobile_report(RESULT)
        rows = {row["id"]: row["severity"] for row in report["manifest"]}
        self.assertEqual(rows["allow_backup"], "warning")
        self.assertEqual(rows["target_sdk"], "warning")          # API 28 is below 31 but not below 28
        self.assertEqual(rows["min_sdk"], "warning")
        self.assertEqual(rows["debuggable"], "secure")           # an absent attribute means not debuggable
        self.assertEqual(rows["exported_components"], "secure")
        self.assertEqual([row["severity"] for row in report["manifest"]], sorted((r["severity"] for r in report["manifest"]), key=["high", "warning", "info", "secure"].index))
        self.assertEqual(rows["permissions"], "info")
        self.assertEqual({row["id"]: row["severity"] for row in report["code"]}["mobile-static-secret_handling"], "warning")
        self.assertEqual(report["counts"]["warning"], 4)
        self.assertEqual(report["app"]["device_ref"], "android-04ab3fc382bfb33e")
        self.assertEqual([c["recheck_available"] for c in report["review_candidates"]], [True, False])

    def test_debuggable_and_old_target_sdk_are_high(self):
        result = json.loads(json.dumps(RESULT))
        result["mobile_assessment"]["application"].update(debuggable=True, target_sdk=26)
        rows = {row["id"]: row["severity"] for row in build_mobile_report(result)["manifest"]}
        self.assertEqual((rows["debuggable"], rows["target_sdk"]), ("high", "high"))

    def test_dangerous_permissions_and_exported_components_are_listed(self):
        result = json.loads(json.dumps(RESULT))
        result["mobile_assessment"]["application"].update(
            requested_permissions=["android.permission.INTERNET", "android.permission.CAMERA"],
            exported_components=["a.b.Main", {"name": "a.b.Svc", "type": "service"}])
        report = build_mobile_report(result)
        self.assertEqual([(p["name"], p["severity"]) for p in report["permissions"]],
                         [("android.permission.CAMERA", "warning"), ("android.permission.INTERNET", "info")])
        self.assertEqual([c["name"] for c in report["components"]], ["a.b.Main", "a.b.Svc"])
        self.assertEqual({r["id"]: r["severity"] for r in report["manifest"]}["exported_components"], "warning")

    def test_only_the_requested_checks_are_rated(self):
        result = json.loads(json.dumps(RESULT))
        result["mobile_assessment"]["requested_checks"] = ["backup_config"]
        self.assertEqual([row["id"] for row in build_mobile_report(result)["manifest"]], ["allow_backup"])


class MobileReportApi(unittest.TestCase):
    def setUp(self):
        self.loaded, self.restore = load_app(gate=False)
        self.client = TestClient(self.loaded.app, base_url="http://localhost")

    def tearDown(self):
        self.client.close()
        self.restore()

    def write(self, run_id, result):
        root = self.loaded.RUNS / run_id
        root.mkdir(parents=True)
        (root / "result.json").write_text(json.dumps(result), encoding="utf-8")

    def test_the_report_is_served_for_a_mobile_run_only(self):
        self.write("a" * 32, RESULT)
        self.write("b" * 32, {"findings": []})
        shown = self.client.get(f"/api/runs/{'a' * 32}/mobile")
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual(shown.json()["app"]["package_name"], "owasp.mstg.uncrackable1")
        self.assertEqual(self.client.get(f"/api/runs/{'b' * 32}/mobile").status_code, 404)
        self.assertEqual(self.client.get(f"/api/runs/{'c' * 32}/mobile").status_code, 404)


if __name__ == "__main__":
    unittest.main()
