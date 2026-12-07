import base64
from collections import Counter
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch

from docx import Document

from console.backend import archive_views
from console.backend.notifications import notifier, notify
from tests.console import test_product
class ConsoleOperations(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)
    make_run = test_product.Product.make_run

    def test_case_lifecycle_and_remediation(self):
        run_id = "archived-ops-fixture"
        agent, _ = self.make_run(run_id)
        (agent / "result.json").write_text(json.dumps({"status": "completed", "assessment": {"findings": [{"name": "Baseline fixture", "cwe_id": "CWE-552", "severity": "low"}]}}))
        (agent / "lifecycle.jsonl").write_text(json.dumps({
            "seq": 2, "action_id": "a2", "phase": "policy_decision", "decision": "deny",
        }) + "\n")
        self.client.post("/api/product/imports/" + run_id).raise_for_status()
        finding_ids = [item["id"] for item in self.client.get(f"/api/runs/{run_id}/findings").json()["items"]]
        self.assertTrue(finding_ids)
        query = {"run_id": run_id}
        alert = self.client.get("/api/alerts", params=query).json()["alerts"][0]["alert_id"]
        update = self.client.post("/api/alerts/state", json={"alert_ids": [alert], "action": "acknowledge"})
        self.assertEqual(update.json()["changed"], 1)
        self.assertEqual(self.client.get("/api/alerts", params={**query, "status": "acknowledged"}).json()["total"], 1)
        case = self.client.post("/api/cases", json={"alert_ids": [alert], "title": "Review"})
        case.raise_for_status()
        self.assertEqual(case.json()["alerts"][0]["status"], "escalated")
        path = "/api/cases/" + case.json()["case_id"]
        self.client.post(path + "/notes", json={"note": "Reviewed"}).raise_for_status()
        self.assertIn(alert, self.client.get(path).json()["alert_ids"])
        self.assertEqual(self.client.post(path + "/transition", json={"action": "resolve"}).json()["status"], "resolved")
        rem = self.client.post("/api/remediations", json={"baseline_run_id": run_id, "original_finding_id": finding_ids[0], "scope": "target_fix", "title": "Fixture"})
        rem.raise_for_status()
        base = "/api/remediations/" + rem.json()["remediation_id"]
        self.client.post(base + "/apply").raise_for_status()
        self.assertEqual(self.client.get(base + "/verification").json()["status"], "pending_retest")
        retest_id = "archived-ops-retest-fixture"
        retest_agent, _ = self.make_run(retest_id)
        retest_agent.joinpath("result.json").write_text(json.dumps({"status": "completed", "assessment": {"findings": [{"name": "Retest fixture", "cwe_id": "CWE-552", "severity": "low"}]}}))
        self.client.post("/api/product/imports/" + retest_id).raise_for_status()
        retest_ids = [item["id"] for item in self.client.get(f"/api/runs/{retest_id}/findings").json()["items"]]
        self.assertTrue(retest_ids)
        self.client.post(base + "/retests", json={"retest_run_id": retest_id, "retest_finding_id": retest_ids[0]}).raise_for_status()
        linked = self.client.get(base + "/verification").json()
        self.assertEqual((linked["original_finding_id"], linked["retest_finding_id"]), (finding_ids[0], retest_ids[0]))
        self.assertEqual(self.client.post("/api/remediations", json={"baseline_run_id": run_id, "original_finding_id": "not-in-run", "scope": "target_fix", "title": "Invalid"}).status_code, 422)
        self.assertEqual(self.client.post(base + "/retests", json={"retest_run_id": retest_id, "retest_finding_id": "not-in-run"}).status_code, 422)
        self.assertEqual(self.client.get("/api/remediations", params={"baseline_run_id": run_id}).json()[0]["kind"], "applied")

    def test_a_name_given_to_a_run_wins_over_the_label_it_started_with(self):
        run_id = "renamed-label-fixture"
        self.make_run(run_id)
        self.client.post("/api/product/imports/" + run_id).raise_for_status()
        started_with = {run_id: {"label": "started-as", "tags": ["web"]}}
        with patch.object(archive_views.ArchiveViews, "run_labels", return_value=started_with):
            self.assertEqual(self.client.get("/api/run-labels").json()["labels"][run_id]["label"], "started-as")
            self.client.patch(f"/api/runs/{run_id}/name", json={"name": "  나루   점검 1차 "}).raise_for_status()
            label = self.client.get("/api/run-labels").json()["labels"][run_id]
            self.assertEqual((label["label"], label["tags"]), ("나루 점검 1차", ["web"]))
            self.client.patch(f"/api/runs/{run_id}/name", json={"name": ""}).raise_for_status()
            self.assertEqual(self.client.get("/api/run-labels").json()["labels"][run_id]["label"], "started-as", "an emptied name brings the label back")

    def test_notification_delivery(self):
        path = "/api/notifications"
        body = {"kind": "webhook", "name": "test sink", "enabled": True,
                "config": {"url": "https://example.org/test-sink"}}
        channel = self.client.post(path + "/channels", json=body)
        channel.raise_for_status()
        self.assertNotIn("example.org/test-sink", channel.text)
        channel_id = channel.json()["channel_id"]
        with self.app.store._connect() as db:
            saved = db.execute("SELECT config FROM notification_channels WHERE channel_id=?", (channel_id,)).fetchone()[0]
        self.assertTrue(saved.startswith("fernet:"))
        events = []
        worker = notifier.Notifier(self.app.store, lambda: events)
        with patch.object(notify.CHANNELS["webhook"], "send", return_value=1) as send:
            worker.scan()
            events.append({"alert_id": "fixture#1", "run_id": "fixture", "rule_id": "roe.violation", "severity": "critical"})
            self.assertEqual(worker.scan(), 1)
            worker.step()
            self.assertEqual(worker.scan(), 0)
            worker.step()
            send.assert_called_once()
        deliveries = self.client.get(path + "/deliveries", params={"channel_id": channel_id}).json()
        self.assertEqual([row["state"] for row in deliveries["deliveries"]], ["sent"])
        self.assertEqual(self.client.delete(path + "/channels/" + str(channel_id)).status_code, 204)

    def test_template_mutations_use_existing_list(self):
        path = "/api/roe/templates"
        form = {"scope_rules": [], "action_rules": []}
        created = self.client.post(path, json={"name": "Fixture", "form": form})
        created.raise_for_status()
        item = created.json()
        self.assertIn(item, self.client.get(path).json())
        detail = path + "/" + item["id"]
        self.assertEqual(self.client.put(detail, json={"name": "Renamed"}).json()["name"], "Renamed")
        self.client.delete(detail).raise_for_status()
        self.assertNotIn(item["id"], [r["id"] for r in self.client.get(path).json()])

    def test_document_preview(self):
        doc = Document()
        doc.add_paragraph("Operations review")
        content = BytesIO()
        doc.save(content)
        path = "/api/roe/extract"
        res = self.client.post(path, json={"filename": "scope.docx", "content_base64": base64.b64encode(content.getvalue()).decode()})
        res.raise_for_status()
        self.assertIn("Operations review", res.json()["text_preview"])
        self.assertEqual(self.client.post(path, json={"filename": "bad.docx", "content_base64": "eA=="}).status_code, 422)

    def test_existing_handlers_and_document_version(self):
        existing = {
            ("GET", "/api/cases/{case_id}"), ("POST", "/api/cases/{case_id}/notes"),
            ("POST", "/api/roe"), ("PUT", "/api/roe/{roe_id}"),
            ("GET", "/api/roe/approval-access"), ("POST", "/api/roe/{roe_id}/approve"),
        }
        prefix = ("/api/alerts", "/api/cases", "/api/roe", "/api/notifications", "/api/remediations")
        routes = [(method, route.path, route.endpoint.__module__) for route in self.app.app.routes
                  if route.path.startswith(prefix) for method in getattr(route, "methods", ())]
        counts = Counter((method, path) for method, path, _ in routes)
        self.assertTrue(all(n == 1 for n in counts.values()))
        self.assertTrue(existing <= {(m, p) for m, p, module in routes if module == "console.backend.page_reads"})
        body = {"company_id": "org", "engagement_id": "review", "environment_id": "qa", "label": "First"}
        new = self.client.post("/api/roe", json=body)
        new.raise_for_status()
        edit = self.client.put("/api/roe/" + str(new.json()["id"]), json={**body, "label": "Revised"})
        self.assertEqual((new.json()["version"], edit.json()["version"]), (1, 2))
