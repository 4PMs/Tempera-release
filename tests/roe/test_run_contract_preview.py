"""The New Run page's "시작 전 확인": the Run contract a start would write, read back before anything starts.

It is the agent config LocalOrchestrator builds, so what the page shows is what the Run gets: objectives and Coverage, workers,
step limit, budgets, model and the approved RoE's Impact policy. Nothing is started and no secret is returned."""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from tests.console.test_console_coverage_config import console_config
from tests.roe.test_roe_impact_policy_page import POLICY, save


def load_app(gate):
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)
    keys = ("TEMPERA_STATE", "TEMPERA_INPUT", "TEMPERA_KEYS", "TEMPERA_CONTROL_GATE")
    saved = {key: os.environ.get(key) for key in keys}
    for key in keys[:3]:
        os.environ[key] = str(root / key.split("_")[1].lower())
    if gate:
        os.environ["TEMPERA_CONTROL_GATE"] = "on"
    else:
        os.environ["TEMPERA_CONTROL_GATE"] = "off"
    loaded = sys.modules.get("console.backend.app")
    app = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")

    def restore():
        for key, value in saved.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
        importlib.reload(sys.modules["console.backend.app"])
        temp.cleanup()
    return app, restore


REQUEST = {"target_url": "http://127.0.0.1:9", "provider": "ollama", "model": "m", "initial_instruction": "review",
           "parallel_workers": 3, "run_token_budget": 50000, "max_steps": 40, "timeout": 300,
           "objectives": [{"goal": "exposed files reviewed", "coverage": ["a", "b"], "completion_conditions": ["findings recorded"]},
                          {"goal": "landing reviewed", "preset": "exposure-review"}]}


class RunContractPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, restore = load_app(gate=False)
        cls.addClassCleanup(restore)
        cls.client = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)

    def preview(self, **extra):
        return self.client.post("/api/runs/contract-preview", json={**REQUEST, **extra})

    def approved_roe(self):
        row = self.client.post("/api/roe", json=save({"impact_policy": {**POLICY, "system_changes": "deny"}})).json()
        return self.client.post(f"/api/roe/{row['id']}/approve", json={"approved_by": "operator"}).json()

    def test_presets_are_the_ones_the_server_applies(self):
        presets = {item["id"]: item["coverage"] for item in self.client.get("/api/runs/objective-presets").json()}
        self.assertIn("config-and-backup-files", presets["exposure-review"])

    def test_the_preview_is_the_config_a_start_writes(self):
        shown = self.preview().json()
        config = console_config(**{k: v for k, v in REQUEST.items() if k not in ("target_url", "provider", "model", "initial_instruction")})
        self.assertEqual(shown["goal"], {"goals": config["goal"]["goals"], "objectives": config["goal"]["objectives"]})
        self.assertEqual(shown["goal"]["goals"], ["exposed files reviewed", "landing reviewed"])
        self.assertEqual(shown["goal"]["objectives"][0]["asset_scope"], [config["target"]["url"]])   # scope is the Run's target, never wider
        self.assertEqual(shown["runtime"], {key: config["runtime"][key] for key in ("max_steps", "unbounded_steps", "worker_count", "max_run_seconds")})
        self.assertEqual((shown["runtime"]["worker_count"], shown["runtime"]["max_steps"], shown["runtime"]["max_run_seconds"]), (3, 40, 300))
        self.assertEqual(shown["budgets"]["run_token_budget"], 50000)
        self.assertEqual((shown["model"]["provider"], shown["model"]["model"]), ("ollama", "m"))

    def test_without_a_step_limit_the_run_is_not_bounded_by_steps(self):
        runtime = self.preview(max_steps=None).json()["runtime"]
        self.assertEqual((runtime["max_steps"], runtime["unbounded_steps"]), (None, True))

    def test_mobile_preview_contains_no_http_target_or_provider_secret(self):
        mobile = self.client.post("/api/runs/contract-preview", json={
            "model": "not-used-for-mobile-profile",
            "mobile": {
                "device_ref": "android-0123456789abcdef",
                "package_name": "owasp.mstg.uncrackable1",
            },
        })

        self.assertEqual(mobile.status_code, 200, mobile.text)
        shown = mobile.json()
        self.assertIsNone(shown["target"])
        self.assertIsNone(shown["model"])
        self.assertEqual(shown["mobile"], {
            "device_ref": "android-0123456789abcdef",
            "package_name": "owasp.mstg.uncrackable1",
            "live_preview": False,
        })

    def test_the_approved_roes_impact_policy_is_the_one_shown(self):
        row = self.approved_roe()
        shown = self.preview(roe_id=row["id"]).json()["roe"]
        self.assertEqual((shown["id"], shown["version"]), (str(row["id"]), row["version"]))
        from console.backend.roe.contract import build_roe_snapshot
        self.assertEqual(shown["policy_hash"], build_roe_snapshot(row)["policy_hash"])      # the snapshot a Run would be admitted under
        self.assertEqual(shown["impact_policy"]["categories"]["data_integrity"]["decision"], "deny")
        self.assertEqual(shown["impact_policy"]["not_enforced_set"], ["system_changes"])

    def test_a_roe_that_could_not_start_a_run_cannot_be_previewed_as_one(self):
        draft = self.client.post("/api/roe", json=save({"impact_policy": POLICY})).json()
        self.assertEqual(self.preview(roe_id=draft["id"]).status_code, 409)       # not approved

    def test_a_request_a_start_would_refuse_is_refused_with_its_reason(self):
        bad = self.preview(objectives=[{"goal": "x", "asset_scope": ["http://elsewhere.example"]}])
        self.assertEqual(bad.status_code, 422)
        self.assertIn("approved target", bad.json()["detail"])
        self.assertEqual(self.preview(objectives=[{"goal": "x", "preset": "no-such-preset"}]).status_code, 422)
        self.assertEqual(self.preview(provider="unknown").status_code, 422)

    def test_no_secret_is_returned_and_a_missing_key_is_said_so(self):
        shown = self.preview(provider="deepseek", model="deepseek-chat", provider_api_key="a-secret-key-1234")
        self.assertNotIn("a-secret-key-1234", shown.text)
        self.assertEqual(shown.json()["model"]["api_key"], "provided")
        missing = self.preview(provider="deepseek", model="model-without-a-saved-key")
        self.assertEqual(missing.status_code, 200)            # the rest is still checked; the page is told the key is missing
        self.assertEqual(missing.json()["model"]["api_key"], "missing")
        self.assertNotIn("preview-only", missing.text)

    def test_a_quick_run_draft_is_written_with_the_contract_that_was_previewed(self):
        # Quick Run reserves a Run (POST /api/runs/draft) and starts it later from the config written now, so the review belongs there.
        import json
        row = self.approved_roe()
        shown = self.preview(roe_id=row["id"]).json()
        draft = self.client.post("/api/runs/draft", json={**REQUEST, "roe_id": row["id"]})
        self.assertEqual(draft.status_code, 202, draft.text)
        written = json.loads((self.app.orchestrator.runs_dir / draft.json()["run_id"] / "agent-config.json").read_text(encoding="utf-8"))
        self.assertEqual(shown["goal"], {"goals": written["goal"]["goals"], "objectives": written["goal"]["objectives"]})
        self.assertEqual(shown["runtime"], {key: written["runtime"][key] for key in ("max_steps", "unbounded_steps", "worker_count", "max_run_seconds")})
        self.assertEqual(shown["roe"]["policy_hash"], written["roe_policy_snapshot"]["policy_hash"])
        # the same refusals as the preview
        self.assertEqual(self.client.post("/api/runs/draft", json={**REQUEST, "objectives": [{"goal": "x", "asset_scope": ["http://elsewhere.example"]}]}).status_code, 422)

    def test_the_default_time_limit_is_unlimited_and_an_explicit_120_is_preserved(self):
        # An omitted value receives the default; an operator-entered 120 remains distinguishable.
        self.assertEqual(self.preview(timeout=None).json()["runtime"]["max_run_seconds"], 0)
        self.assertEqual(self.preview(timeout=120).json()["runtime"]["max_run_seconds"], 120)
        self.assertEqual(self.preview(timeout=60).json()["runtime"]["max_run_seconds"], 60)
        self.assertEqual(self.preview(timeout=600).json()["runtime"]["max_run_seconds"], 600)

    def test_exhaustive_assessment_default_time_limit_is_unlimited(self):
        self.assertEqual(self.preview(exhaustive_assessment=True, timeout=None).json()["runtime"]["max_run_seconds"], 0)

    def test_nothing_is_started(self):
        before = self.client.get("/api/runs").json()
        self.preview()
        self.assertEqual(self.client.get("/api/runs").json(), before)


class PreviewNeedsTheOperator(unittest.TestCase):
    def test_a_write_without_the_operator_is_refused(self):
        app, restore = load_app(gate=True)
        self.addCleanup(restore)
        with TestClient(app.app, base_url="http://localhost") as client:
            self.assertEqual(client.post("/api/runs/contract-preview", json=REQUEST).status_code, 403)
            self.assertEqual(client.get("/api/runs/objective-presets").status_code, 200)


if __name__ == "__main__":
    unittest.main()
