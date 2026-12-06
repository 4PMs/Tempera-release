import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OSS_DIR = ROOT / "scripts" / "oss-research"
if str(OSS_DIR) not in sys.path:
    sys.path.insert(0, str(OSS_DIR))

import oss_research  # noqa: E402


class OssResearchToolingTests(unittest.TestCase):
    def test_paperless_roe_matches_authoritative_contract(self):
        payload = oss_research.load_roe_payload(OSS_DIR / "paperless_roe.json")
        snapshot = oss_research.validate_roe_payload(payload)
        self.assertEqual(snapshot["schema_version"], "roe-run-snapshot.v1")
        impact = snapshot["compiled_policy"]["impact_policy"]
        self.assertEqual(impact["data_integrity"]["decision"], "deny")
        self.assertEqual(impact["business_side_effects"]["decision"], "require_approval")
        self.assertEqual(impact["unknown"], "require_approval")
        self.assertEqual(impact["no_signal"], "allow")

    def test_loopback_guard_rejects_public_and_remote_hosts(self):
        self.assertEqual(
            oss_research.ensure_loopback_url("http://127.0.0.1:18000/"),
            "http://127.0.0.1:18000",
        )
        self.assertEqual(
            oss_research.ensure_loopback_url("http://localhost:8080"),
            "http://localhost:8080",
        )
        for bad in ("https://demo.paperless-ngx.com", "http://192.168.1.50:8000", "ftp://127.0.0.1:21"):
            with self.assertRaises(ValueError):
                oss_research.ensure_loopback_url(bad)

    def test_register_local_research_validates_and_approves_via_console_api(self):
        calls = []

        def fake_requester(base, method, path, body=None):
            calls.append((base, method, path, body))
            if path == "/api/environments":
                return 201, {"name": body["name"]}
            if path == "/api/roe":
                return 200, {"id": 42, "status": "draft"}
            if path == "/api/roe/42/approve":
                return 200, {"id": 42, "status": "approved"}
            raise AssertionError(f"unexpected path: {path}")

        res = oss_research.register_local_research(
            "http://127.0.0.1:8080",
            "http://127.0.0.1:18000",
            OSS_DIR / "paperless_roe.json",
            requester=fake_requester,
        )
        self.assertEqual(res["roe_id"], 42)
        self.assertEqual(res["roe_status"], "approved")
        self.assertEqual([c[2] for c in calls], ["/api/environments", "/api/roe", "/api/roe/42/approve"])
        self.assertFalse(calls[0][3]["auto_recon"])

    def test_export_dossier_separates_agent_claim_from_gateway_and_marks_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run_001"
            agent_dir = run_dir / "agent" / "runs" / "run_001"
            agent_dir.mkdir(parents=True)
            (run_dir / "config.json").write_text(json.dumps({
                "run_id": "run_001",
                "target_url": "http://127.0.0.1:18000",
                "roe_rs_masking_mode": "full",
                "roe_policy_snapshot": {"policy_id": "7", "policy_hash": "abc123"},
            }), encoding="utf-8")
            (run_dir / "result.json").write_text(json.dumps({
                "run_id": "run_001",
                "assessment": {
                    "findings": [
                        {"title": "Draft IDOR candidate", "cwe_id": "CWE-639", "endpoint_key": "/api/documents/2/"}
                    ]
                },
            }), encoding="utf-8")
            (run_dir / "gateway-closure.json").write_text(json.dumps({
                "session": "finalized",
                "seal": "sealed",
                "integrity": "ok",
                "verification": "verified_against_gateway",
            }), encoding="utf-8")
            (agent_dir / "verification-shadow.json").write_text(json.dumps({"findings": []}), encoding="utf-8")
            (agent_dir / "verification-gateway.json").write_text(json.dumps({
                "stage": "post_run_gateway",
                "gateway": {"independent": True},
            }), encoding="utf-8")

            data = oss_research.collect_run_artifacts(run_dir)
            doc = oss_research.render_dossier(data)

        self.assertIn("UNVERIFIED_CANDIDATE", doc)
        self.assertIn("DO_NOT_SUBMIT", doc)
        self.assertIn("PENDING_MANUAL_VERIFICATION", doc)
        self.assertIn("Draft IDOR candidate", doc)
        self.assertIn("integrity=ok", doc)
        for heading in (
            "## 1. 대상 및 버전",
            "## 2. 연구 허용 정책",
            "## 3. 정상 보안 요구사항",
            "## 4. 실제 관측 결과",
            "## 5. 독립 Gateway 증적",
            "## 6. 시스템 상태 변경 여부",
            "## 7. 수동 검증 결과",
            "## 8. 기존 Advisory 중복 여부",
            "## 9. 확인되지 않은 한계",
        ):
            self.assertIn(heading, doc)


if __name__ == "__main__":
    unittest.main()
