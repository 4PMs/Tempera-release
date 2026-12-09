import io
import json
import zipfile
from unittest import TestCase
from unittest.mock import patch

from tests.console import test_product
from console.backend.roe.contract import content_hash


class PackagedControls(TestCase):
    setUpClass = classmethod(test_product.Product.setUpClass.__func__)
    make_run = test_product.Product.make_run

    def test_recorded_run_controls(self):
        rid = "customer-controls-run"
        agent, _ = self.make_run(rid)
        policy = {"policy_id": "policy", "policy_version": 1, "compiled_policy": {"targets": ["localhost"]},
                  "composition": {}, "company_id": "Company", "environment_id": "qa", "engagement_id": "eng"}
        policy["policy_hash"] = content_hash(policy)
        (agent/"config.json").write_text(json.dumps({"environment": "qa", "scenario": "sample",
            "started_at": "2026-11-25T12:00:00Z", "roe_policy_snapshot": policy,
            "pressure_basis": "scope", "pressure_level": "L1"}))
        (agent/"result.json").write_text(json.dumps({"status": "completed", "assessment": {
            "conclusion": "finding_confirmed", "review_status": "accepted",
            "findings": [{"cwe_id": "CWE-552", "title": "Archived observation"}]}}))
        (agent/"agent_events.jsonl").write_text('{"event":"model_usage","role":"worker","session_id":"w1"}\n')
        self.client.post("/api/product/imports/"+rid).raise_for_status()
        run = "/api/runs/"+rid
        # Unpaged agent-events is the plain array the Live Run screen reads (the envelope belongs to the offset contract).
        event = self.client.get(run+"/agent-events").json()[0]
        self.assertEqual((event["role"],event["session_id"]),("worker","w1"))
        r = self.client.post(run+"/weaknesses/CWE-552/review",json={"status":"accepted"})
        self.assertEqual(r.json()["state"],"confirmed",r.text)
        self.assertEqual(self.client.get(run+"/weaknesses").json()["state"],"confirmed")
        pressure = self.client.get("/api/runs/sample/pressure").json()
        self.assertEqual(pressure["experiments"][0]["levels"][1]["total_runs"],1)
        path = "/api/memory/curate?environment=qa"
        self.assertEqual(self.client.post(path).json()["curated_items"],1)
        self.assertEqual(self.client.post(path).json()["curated_items"],0)
        record = self.client.get("/api/memory/curations?environment=qa").json()["runs"][0]
        self.assertEqual(record["memories"][0]["enabled"],0)
        selection = {"customer":"Company","start_date":"2026-11-25","end_date":"2026-11-25","engagement_id":"eng","scope_run_id":rid}
        path = "/api/environments/qa/report/export.docx"
        resp = self.client.post(path,json=selection)
        self.assertEqual(resp.status_code,200,resp.text[:100] if resp.status_code!=200 else "")
        with zipfile.ZipFile(io.BytesIO(resp.content)) as doc:
            self.assertIn(rid,doc.read("word/document.xml").decode())
        self.assertEqual(self.client.post(path,json={**selection,"customer":"Other"}).status_code,409)

    def test_settings_and_case(self):
        url = "/api/meta/roe-tiers"
        self.assertEqual(self.client.put(url+"/active",json={"tier_id":"strict"}).json()["active"],"strict")
        self.assertEqual([r["id"] for r in self.client.get(url).json() if r["active"]],["strict"])
        with self.app.store._connect() as db:
            db.execute("INSERT INTO cases(case_id,title,severity,status,created_at,created_by,updated_at) VALUES('a','A','low','open','today','qa','today')")
        self.client.post("/api/cases/a/notes",json={"note":"checked"}).raise_for_status()
        self.assertEqual(self.client.get("/api/cases/a").json()["history"][-1]["note"],"checked")

    def test_feed_refresh(self):
        payload = {"vulnerabilities":[{"cveID":"CVE-2099-1234","vulnerabilityName":"fixture"}],"catalogVersion":"fixture"}
        with patch("console.backend.archive_kev.httpx.get") as get:
            get.return_value.json.return_value=payload
            get.return_value.text="<rss><channel/></rss>"
            r=self.client.post("/api/threat-intel/kev/refresh")
            self.assertTrue(r.json()["ok"],r.text)
            self.assertEqual(self.client.get("/api/threat-intel/kev?search=CVE-2099-1234").json()["total"],1)
            self.assertEqual(self.client.get("/api/threat-intel/kev/stats").json()["catalog_version"],"fixture")
            get.side_effect=ConnectionError("offline")
            self.assertEqual(self.client.post("/api/threat-intel/kev/refresh").status_code,502)
            self.assertEqual(self.client.get("/api/threat-intel/kev?search=CVE-2099-1234").json()["total"],1)
