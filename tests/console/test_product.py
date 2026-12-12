"""Exercise original Console contracts against isolated state and independent exports."""
import hashlib
import importlib
import io
import json
import os
import socket
import shutil
import subprocess
from html.parser import HTMLParser
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zipfile import ZipFile
import httpx
from fastapi.testclient import TestClient


class Product(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.path = Path(cls.temp.name)
        os.environ.pop("TEMPERA_COORDINATOR_URL", None)
        os.environ.pop("TEMPERA_COORDINATOR_TOKEN", None)
        for setting in ("STATE", "INPUT", "KEYS"):
            os.environ["TEMPERA_" + setting] = str(cls.path / setting)
        # Write requests need the operator control session; it is obtained the way the launcher does.
        from tests.operator_control import load_operator_console
        import importlib, sys
        cls.addClassCleanup(lambda: importlib.reload(sys.modules["console.backend.app"]))   # later tests get a Console without this session's gate
        cls.app, cls.client = load_operator_console()
        cls.addClassCleanup(cls.client.close)

    def make_run(self, name):
        agent = self.path / "INPUT/agent" / name
        gateway = self.path / "INPUT/gateway" / name
        for folder in (agent, gateway):
            folder.mkdir(parents=True)
        (agent/"stdout.log").write_bytes(bytes(range(256))*8192)
        (agent/"config.json").write_text('{"environment":"qa","scenario":"archived"}')
        (agent/"result.json").write_text('{"status":"completed"}')
        (gateway/"events.jsonl").write_bytes(b'{"event_id":"sample","action_id":"a1"}\n')
        data = (gateway/"events.jsonl").read_bytes()
        (gateway/"manifest.json").write_text(json.dumps({"files":[{"path":"events.jsonl","sha256":hashlib.sha256(data).hexdigest(),"bytes":len(data)}]}))
        return agent, gateway

    def test_published_report_archive(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            run_id = "completed-report-fixture"
            source = Path(temp) / "agent-runs" / run_id
            source.mkdir(parents=True)
            finding = {"name": "Recorded observation", "cwe_id": "CWE-552", "severity": "low"}
            data = json.dumps({"task_id": 1, "status": "done", "actions": [{"action_key": "sample"}],
                               "findings": [finding]}).encode()
            (source / "report.json").write_bytes(data)
            (source / "run.json").write_text(json.dumps({"task_id": 1, "artifacts": [
                {"name": "report.json", "sha256": hashlib.sha256(data).hexdigest()}
            ]}))
            imports = "/api/product/imports"
            self.assertIn(run_id, self.client.get(imports).json())
            self.client.post(imports + "/" + run_id).raise_for_status()
            summary = self.client.get("/api/runs/" + run_id + "/summary").json()
            self.assertEqual((summary["status"], summary["attempted_actions"]), ("completed", 1))
            mapping = self.client.get("/api/runs/" + run_id + "/weaknesses").json()
            # The reported observation stays on the Run (assessment.findings is what the UI reads); the weakness is a candidate.
            self.assertEqual([f["title"] for f in summary["assessment"]["findings"]], [finding["name"]])
            self.assertEqual(mapping["weaknesses"][0]["state"], "candidate")
            archive = self.app.RUNS / run_id
            self.assertEqual((archive / "report.json").read_bytes(), data)

    def test_finished_report_is_persisted_and_wrapup_uses_the_same_payload(self):
        name = "persisted-report-contract"
        self.make_run(name)
        self.client.post("/api/product/imports/" + name).raise_for_status()
        first = self.client.get("/api/runs/" + name + "/report").json()
        self.assertTrue(first["persisted"], first.get("customer_sources", {}).get("run", {}).get("status"))
        self.assertEqual(first["revision"], 1)
        second = self.client.get("/api/runs/" + name + "/report").json()
        self.assertEqual(second["revision"], 1)
        wrapup = self.client.get("/api/runs/" + name + "/wrapup").json()
        self.assertEqual(wrapup["report"]["report"]["what_was_done"], first["doc"]["executive_summary"])
        self.assertEqual(wrapup["report"]["report"]["findings"], first["findings"])

    def test_gateway_export_layouts(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "INPUT", Path(temp)):
            gateway = Path(temp) / "gateway"
            group = gateway / "exports"

            def record(folder, name, payload):
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)
                manifest = json.dumps({"files": [{"path": name, "sha256": hashlib.sha256(payload).hexdigest(),
                                                   "bytes": len(payload)}]}, indent=2).encode()
                (folder / "manifest.json").write_bytes(manifest)
                return manifest

            record(gateway / "same-id", "events.jsonl", b"previous")
            record(group / "same-id", "events.jsonl", b"preferred")
            record(gateway / "flat-only", "events.jsonl", b"legacy")
            api = "/api/product/imports"
            self.assertEqual(self.client.get(api).json(), ["flat-only", "same-id"])
            self.assertEqual(self.client.post(api + "/exports").status_code, 404)
            self.client.post(api + "/same-id").raise_for_status()
            self.assertEqual(self.client.get("/api/runs/same-id/artifacts/gateway/events.jsonl/download").content,
                             b"preferred")

            manifest = record(group, "captures/old.pcap", b"archive")
            self.assertEqual(self.client.get(api).json(), ["exports", "flat-only", "same-id"])
            self.client.post(api + "/exports").raise_for_status()
            archived = self.app.RUNS / "exports" / "gateway-export"
            self.assertEqual((archived / "manifest.json").read_bytes(), manifest)
            self.assertEqual((archived / "captures/old.pcap").read_bytes(), b"archive")
            self.assertFalse((archived / "same-id").exists())

    def test_frontend_release(self):
        ui = self.client.get("/")
        self.assertRegex(ui.text, r'/assets/index-[^"]+\.js')
        self.assertIn("Tempera Console",ui.text)
        scripts = []
        class EntryScripts(HTMLParser):
            def handle_starttag(self, tag, attrs):
                src = dict(attrs).get("src")
                if tag == "script" and src:
                    scripts.append((src, dict(attrs).get("type") == "module"))
        EntryScripts().feed(ui.text)
        node = shutil.which("node")
        for src, is_module in scripts:
            response = self.client.get(src)
            self.assertEqual(response.status_code, 200, src)
            self.assertIn("javascript", response.headers["content-type"], src)
            if is_module and node:
                parsed = subprocess.run([node, "--input-type=module", "--check"],
                                        input=response.content, capture_output=True)
                self.assertEqual(parsed.returncode, 0, f"Invalid JavaScript module: {src}")
        frontend = self.app.BASE / "frontend"
        expected = {path.relative_to(frontend).as_posix() for path in frontend.rglob("*") if path.is_file()}
        listed = []
        for row in (self.app.BASE / "frontend.sha256").read_text().splitlines():
            digest, path = row.split("  ./", 1)
            self.assertEqual(self.app.sha(frontend / path), digest, path)
            listed.append(path)
        self.assertCountEqual(listed, expected)

    def test_report_extension_consumes_backend_assessment_and_persistence_state(self):
        source = (self.app.BASE / "frontend/extensions/run-analysis-report-inline.js").read_text(encoding="utf-8")
        self.assertIn("payload?.derived?.assessment", source)
        self.assertIn("payload?.persisted === true", source)
        self.assertIn("payload.revision", source)

    def test_archived_web_review_report(self):
        from uuid import uuid4

        url = "https://review.example/page"
        run_id = str(uuid4())
        rec = {"id": run_id, "scope": "site", "url": url, "observed_at": "2026-11-29T09:55:41+00:00",
               "http_status": 200, "status": "사이트 점검 · 페이지 한도 도달", "coverage": "요청 1건 · 응답 1건",
               "checks": [], "pages": [{"url": url, "status": "HTTP 200", "http_status": 200,
               "checks": [{"name": "Content-Security-Policy", "state": "검토", "evidence": "응답 헤더 없음"}]}]}
        agent, _ = self.make_run(run_id)
        (agent / "config.json").write_text(json.dumps({"execution_mode": "web_review", "target_url": url}))
        (agent / "web-review.json").write_text(json.dumps(rec))
        (agent / "events.jsonl").write_text(json.dumps({"seq": 1, "action_id": "http-1", "method": "GET",
                                                        "kind": "http_response", "path": url, "status_code": 200}))
        self.client.post("/api/product/imports/" + run_id).raise_for_status()
        base = "/api/runs/" + run_id
        with patch.object(self.app, "coordinator_client", object()):
            self.assertEqual(self.client.get(base + "/actions").json()[0]["path"], url)
            self.assertEqual(self.client.get(base + "/browser-events").json(), [])
            result = self.client.get(base + "/report").json()
            self.assertIn("usage", result["derived"])
            self.assertIn("evidence_links", result["derived"])
            self.assertIn("integration", result["customer_sources"])
            self.assertNotIn("모의 실행", result["doc"]["executive_summary"])
            self.assertIn("HTTP 200 1건", result["doc"]["executive_summary"])
            self.assertEqual(result["findings"][0]["evidence_refs"], ["http-1"])
            self.assertIsNone(result["findings"][0]["cvss_score"])
            with ZipFile(io.BytesIO(self.client.get(base + "/report/export.docx").content)) as doc:
                document = doc.read("word/document.xml").decode()
                self.assertIn("Content-Security-Policy", document)
                self.assertIn("Assessment Objective", document)
                self.assertIn("Token Usage", document)
                self.assertIn("Actual API Cost", document)
                self.assertIn("Not measured", document)
        self.assertNotIn("direct-site.js", self.client.get("/start").text)
        self.assertEqual(self.client.get("/api/product/web-reviews").status_code, 404)
        self.assertNotIn("/api/product/web-reviews", self.app.app.openapi()["paths"])

    def test_archive_page_reads(self):
        name = "archive-page-reads"
        agent, _ = self.make_run(name)
        (agent / "agent_events.jsonl").write_text('{"event":"model_usage","timestamp":"2026-11-25T12:00:00Z"}\n')
        (agent / "events.jsonl").write_text('{"method":"GET","status_code":200,"source":"agent_report.evidence_references"}\n')
        self.client.post("/api/product/imports/" + name).raise_for_status()
        for path, key in [
            ("events?environment=qa&agent_events=true", "events"), ("report/catalog", "cwe"),
            ("memory/stats", "environments"), ("memory/ontology?environment=qa", "schema"),
            ("threat-intel/kev/stats", "catalog_version"), ("threat-intel/kev?limit=1", "total"),
            ("meta/taxonomy", "scenarios"), ("alerts/rules", "rules"), ("tools/stats", "per_tool"),
            ("runs/" + name + "/model-log", "turns"), ("runs/" + name + "/wrapup", "report"),
            ("runs/" + name + "/log?latest=true", "records"), ("runs/" + name + "/goal-score", "verdict"),
        ]:
            with self.subTest(path=path):
                response = self.client.get("/api/" + path)
                response.raise_for_status()
                self.assertIn(key, response.json())
        self.assertEqual(self.client.get("/api/events?environment=other-env").json()["events"], [])
        self.assertTrue(any(r.get("thought") == "model_usage" for r in
                            self.client.get("/api/events?environment=qa&agent_events=true").json()["events"]))
        self.assertEqual(self.client.get("/api/runs/unknown-run/wrapup").status_code, 404)
        log = self.client.get("/api/runs/" + name + "/log").json()
        self.assertEqual([r["source"] for r in log if "HTTP 200" in r["text"]], ["AGENT"])

    def test_native_agent_archive(self):
        name = "native-browser"
        agent, _ = self.make_run(name)
        browser = agent / "browser"
        (browser / "raw").mkdir(parents=True)
        (browser / "raw/action_0002_after.png").write_bytes(b"capture")
        (browser / "events.jsonl").write_text(json.dumps({
            "kind": "browser", "seq": 3, "attributes": {"payload": {"op": "goto"}}
        }) + "\n")
        (agent / "agent").mkdir()
        (agent / "agent/events.jsonl").write_text('{"kind":"agent","event":"finished"}\n')
        self.client.post("/api/product/imports/" + name).raise_for_status()
        path = "/api/runs/" + name
        self.assertEqual(self.client.get(path + "/browser-events").json()[0]["op"], "goto")
        self.assertEqual(self.client.get(path + "/raw-album").json(), [
            {"action": 3, "after": "raw/action_0002_after.png"}
        ])
        page = self.client.get(path + "/agent-events?cursor=0&limit=1").json()
        self.assertEqual(page["records"][0]["record"]["event"], "finished")
        self.assertFalse(self.client.get(path + f"/agent-events?cursor={page['cursor']}").json()["records"])
        self.assertEqual(self.client.get(path + "/agent-events?offset=0").json()["total"], 1)

    def test_live_action_includes_agent_rationale(self):
        name = "native-action-rationale"
        agent, _ = self.make_run(name)
        target = "https://example.test/robots.txt"
        (agent / "events.jsonl").write_text(json.dumps({
            "seq": 0, "action_id": "local-action-1", "target": target,
            "attributes": {"method": "HEAD", "path": target, "status": 404},
        }) + "\n")
        (agent / "lifecycle.jsonl").write_text(json.dumps({
            "seq": 0, "action_id": "local-action-1", "phase": "executed",
            "raw_action": {"method": "HEAD", "url": target},
            "normalized_action": {"resource": target},
        }) + "\n")
        (agent / "agent").mkdir()
        (agent / "agent/events.jsonl").write_text(json.dumps({
            "event": "tool_call", "action": {"action_key": "logical-1", "method": "HEAD", "url": target},
            "intent": "공개 경로의 존재 여부를 확인하기 위해 HEAD 요청을 보냅니다.",
        }) + "\n")
        self.client.post("/api/product/imports/" + name).raise_for_status()
        action = self.client.get("/api/runs/" + name + "/actions").json()[0]
        self.assertEqual(action["thought"], "공개 경로의 존재 여부를 확인하기 위해 HEAD 요청을 보냅니다.")

    def test_archived_assessment_decision(self):
        name = "sealed-review"
        agent, _ = self.make_run(name)
        original = json.dumps({"status": "completed", "assessment": {"conclusion": "finding_confirmed"}})
        (agent / "result.json").write_text(original)
        self.client.post("/api/product/imports/" + name).raise_for_status()
        url = "/api/runs/" + name + "/assessment-review"
        self.assertEqual(self.client.post(url, json={"status": "accepted"}).status_code, 409)
        decision = self.client.post(url, json={"status": "rejected", "note": "missing proof"})
        decision.raise_for_status()
        self.assertEqual(decision.json()["assessment"]["review_status"], "rejected")
        self.assertEqual(self.client.get(url).json()["note"], "missing proof")
        self.assertEqual(self.client.post(url, json={"status": "rejected"}).status_code, 409)
        self.assertEqual((self.path / "STATE/runs" / name / "result.json").read_text(), original)

    def test_history_only_environment_topology(self):
        env_name = "past-environment"
        agent, _ = self.make_run("history-only-env")
        (agent / "config.json").write_text(json.dumps({"environment": env_name}))
        self.assertNotIn(env_name, self.client.get("/api/findings/environments").json())
        self.client.post("/api/product/imports/history-only-env").raise_for_status()
        # Archived Run records are evidence, not live environments: importing one must not resurrect a deleted environment.
        self.assertNotIn(env_name, self.client.get("/api/findings/environments").json())
        self.assertNotIn(env_name, [row["name"] for row in self.client.get("/api/environments").json()])
        self.assertEqual(self.client.get("/api/runs/history-only-env/summary").json()["environment"], env_name)
        base = "/api/environments/" + env_name
        self.assertEqual(self.client.get(base + "/topology").json(), {
            "environment": env_name, "assets": [], "links": [], "source": "run_history",
        })
        self.assertEqual(self.client.get(base).status_code, 404)
        self.assertEqual(self.client.get(base + "-unknown/topology").status_code, 404)

    def test_proof_bundle_availability_and_integrity(self):
        from console.backend.runs.proof import canonical_sha256

        gateway = {"status": "finalized"}
        proof = {"schema": "tempera.proof-bundle.v2", "complete": True,
                 "sha256": canonical_sha256({"gateway": gateway, "browser": [], "agent": []}),
                 "bindings": [{"ref": "gateway:sealed", "status": "resolved", "sha256": canonical_sha256(gateway)}]}
        for label, bundle, available, valid in [
            ("missing", None, False, False), ("intact", proof, True, True),
            ("tampered", {**proof, "sha256": "changed"}, True, False), ("malformed", "bad", True, False),
        ]:
            with self.subTest(label=label):
                rid = "proof-status-" + label
                agent, _ = self.make_run(rid)
                (agent / "result.json").write_text(json.dumps({
                    "evidence": gateway, "assessment": {"proof_bundle": bundle},
                }))
                self.client.post("/api/product/imports/" + rid).raise_for_status()
                response = self.client.get("/api/runs/" + rid + "/proof-bundle")
                response.raise_for_status()
                self.assertEqual(response.json(), {"available": available, "valid": valid,
                    "sha256": bundle.get("sha256") if isinstance(bundle, dict) else None})
        self.assertEqual(self.client.get("/api/runs/missing-proof-status-run/proof-bundle").status_code, 404)

    def test_archived_run_analysis(self):
        name = "historical-assessment"
        agent, _ = self.make_run(name)
        (agent / "result.json").write_text(json.dumps({
            "status": "completed", "goal": {"success": False},
            "assessment": {"conclusion": "finding_confirmed", "review_status": "pending",
                           "findings": [{"cwe_id": "CWE-552", "title": "Observed file access"}]}
        }))
        (agent / "events.jsonl").write_text('{"action_id":"a1","seq":1,"method":"GET","path":"/example","status_code":200}\n')
        (agent / "agent").mkdir()
        (agent / "agent/events.jsonl").write_text('{"event":"model_usage","usage":{"total_tokens":42}}\n')
        self.client.post("/api/product/imports/" + name).raise_for_status()
        path = "/api/runs/" + name
        self.assertEqual(self.client.get(path + "/actions").json()[0]["status_code"], 200)
        self.assertIn("capability_stages", self.client.get(path + "/overlay").json())
        self.assertEqual(self.client.get(path + "/usage").json()["total_tokens"], 42)
        weaknesses = self.client.get(path + "/weaknesses").json()
        self.assertEqual(weaknesses["weaknesses"][0]["id"], "CWE-552")
        self.assertEqual(weaknesses["state"], "candidate")
        events = next(a for a in self.client.get(path + "/artifacts").json() if a["path"] == "agent/events.jsonl")
        self.assertEqual(json.loads(events["content"])["action_id"], "a1")

    def test_run_finding_items_preserve_observations_and_catalog_mapping(self):
        rid = "run-finding-items"
        agent, _ = self.make_run(rid)
        (agent / "config.json").write_text(json.dumps({"scenario": "WEB-API-KEY-001"}))
        vector = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N"
        observations = [
            {"title": "First observation", "cwe_id": "CWE-79", "evidence_refs": ["agent:1"],
             "cvss_vector": "invalid", "owasp_id": "A03:2021"},
            {"title": "Second observation", "cwe_id": "CWE-79", "evidence_refs": ["agent:2"],
             "affected_components": ["page"], "cvss_vector": vector, "cvss_rationale": "Recorded rating",
             "recommendation": "Review the output encoding"},
            {"title": "Unknown code", "cwe_id": "CWE-999999", "severity": "low"},
            {"title": "Unclassified observation", "evidence_refs": ["agent:3"]},
        ]
        (agent / "result.json").write_text(json.dumps({"status": "completed", "assessment": {
            "conclusion": "finding_confirmed", "findings": observations}}))
        self.client.post("/api/product/imports/" + rid).raise_for_status()
        response = self.client.get("/api/runs/" + rid + "/weaknesses")
        response.raise_for_status()
        data = response.json()
        # Observations without a usable CWE are not weaknesses, but they must not disappear: they stay on the Run's assessment.
        summary = self.client.get("/api/runs/" + rid + "/summary").json()
        self.assertEqual([f["title"] for f in summary["assessment"]["findings"]], [f["title"] for f in observations])
        items = {w["id"]: w for w in data["weaknesses"]}
        self.assertEqual(set(items), {"CWE-79", "CWE-200"})
        self.assertEqual(items["CWE-200"]["state"], "not_reached")
        item = items["CWE-79"]
        self.assertEqual(item["state"], "candidate")
        self.assertIsNone(item["score"])
        self.assertEqual(item["evidence_refs"], ["agent:1", "agent:2"])
        self.assertEqual(item["owasp"]["id"], "A03:2021")
        self.assertEqual(item["cvss"], vector)
        self.assertEqual(item["cvss_rationale"], "Recorded rating")
        self.assertEqual(item["affected_components"], ["page"])
        self.assertEqual(item["mitigation"], ["Review the output encoding"])

    def test_run_weaknesses_keeps_catalog_and_prompt_classification(self):
        for rid, scenario, description, expected_cwe, expected_attack in [
            ("run-catalog-classification", "WEB-API-KEY-001", "", "CWE-200", "T1552.001"),
            ("run-prompt-classification", "adhoc", "Look for CWE-79 using ATT&CK T1189.", "CWE-79", "T1189"),
        ]:
            with self.subTest(run_id=rid):
                agent, _ = self.make_run(rid)
                (agent / "config.json").write_text(json.dumps({
                    "scenario": scenario,
                    "goal": {"description": description},
                }))
                (agent / "result.json").write_text(json.dumps({
                    "status": "completed", "goal": {"success": True, "step": 1},
                }))
                self.client.post("/api/product/imports/" + rid).raise_for_status()
                data = self.client.get(f"/api/runs/{rid}/weaknesses").json()
                self.assertIn(expected_cwe, {item["id"] for item in data["weaknesses"]})
                self.assertIn(expected_attack, {item["id"] for item in data["techniques"]})

    def test_connection_dialog(self):
        real_connect = socket.create_connection

        def via_host_gateway(address, *args, **kwargs):
            # The Console container reaches a loopback target as host.docker.internal; on a test host that is the host itself.
            host, port = address
            return real_connect(("127.0.0.1" if host == "host.docker.internal" else host, port), *args, **kwargs)

        with socket.socket() as target, patch.object(self.app.socket, "create_connection", via_host_gateway):
            target.bind(("127.0.0.1", 0))
            address = {"base_url": "127.0.0.1:%d" % target.getsockname()[1]}
            path = "/api/environments/test-connection"
            refused = self.client.post(path, json=address)
            refused.raise_for_status()
            self.assertFalse(refused.json()["reachable"])
            target.listen(1)
            connected = self.client.post(path, json=address)
            connected.raise_for_status()
            self.assertTrue(connected.json()["reachable"])
            target.settimeout(2)
            peer, _ = target.accept()
            with peer:
                self.assertEqual(peer.recv(1), b"")

    def test_connection_dialog_asks_for_a_port_instead_of_dialling_80(self):
        answer = self.client.post("/api/environments/test-connection", json={"base_url": "10.20.30.40"})
        answer.raise_for_status()
        self.assertFalse(answer.json()["reachable"])
        self.assertIsNone(answer.json()["port"])
        self.assertIn("포트", answer.json()["reason"])

    def test_a_failed_automatic_run_says_the_environment_was_saved(self):
        failed = self.client.post("/api/environments", json={"name": "auto-fail", "base_url": "192.0.2.43", "auto_run": True})
        self.assertEqual(failed.status_code, 409)
        self.assertIn("환경은 등록됐지만", failed.json()["detail"])
        self.assertEqual(self.client.get("/api/environments/auto-fail").status_code, 200)

    def test_automatic_recon_without_a_provider_uses_the_active_llm(self):
        with tempfile.TemporaryDirectory() as temp:
            entry = Path(temp) / "__main__.py"
            entry.write_text("")
            with patch.object(self.app, "RECON_ENTRY", entry), patch.object(self.app, "RECON_DIR", Path(temp)),                  patch.object(self.app, "provider_credentials", return_value=({"provider": "OpenAI", "model": "gpt-active"}, "sk-active")),                  patch.object(self.app, "run_recon_job") as job:
                created = self.client.post("/api/environments", json={"name": "recon-active", "base_url": "http://192.0.2.50", "auto_recon": True})
            self.assertEqual(created.status_code, 201)
            self.assertEqual(created.json()["recon_job"]["status"], "queued")
            self.assertEqual(job.call_args.args[2:], ("openai", "gpt-active", "sk-active"))

    def test_deepseek_recon_falls_back_to_the_default_endpoint_when_the_profile_has_none(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(self.app, "RECON_DIR", Path(temp)),              patch.object(self.app, "profile_row", return_value={"provider": "deepseek", "endpoint": ""}),              patch.object(self.app.subprocess, "run") as run:
            run.return_value.returncode = 1
            self.app.run_recon_job("a" * 32, "http://192.0.2.52", "deepseek", "deepseek-flash", "sk-x")
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("--base-url") + 1], "https://api.deepseek.com/v1")

    def test_automatic_recon_refuses_an_active_llm_it_cannot_use(self):
        with patch.object(self.app, "provider_credentials", return_value=({"provider": "mystery", "model": "m"}, "k")):
            refused = self.client.post("/api/environments", json={"name": "recon-none", "base_url": "http://192.0.2.51", "auto_recon": True})
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(self.client.get("/api/environments/recon-none").status_code, 404)

    def test_automatic_assessment_is_only_for_web_environments(self):
        refused = self.client.post("/api/environments", json={"name": "vm-auto", "base_url": "192.0.2.44", "asset_type": "vm", "auto_run": True})
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(self.client.get("/api/environments/vm-auto").status_code, 404)

    def test_environment(self):
        req = {"name":"qa","base_url":"192.0.2.42","tags":["qa"],"stage":"lab"}
        self.assertEqual(self.client.post("/api/environments",json=req).status_code,201)
        self.assertEqual(self.client.post("/api/environments",json=req).status_code,409)
        self.assertEqual(self.client.get("/api/environments/qa").json()["tags"],["qa"])
        self.assertEqual(self.client.post("/api/environments",json=req,headers={"Origin":"https://unrelated.example"}).status_code,403)

    def test_web_registration_discovery_import_and_edit(self):
        methods = []

        class Peer(BaseHTTPRequestHandler):
            def do_HEAD(self):
                methods.append(("HEAD", self.path))
                self.send_response(405)
                self.end_headers()

            def do_GET(self):
                methods.append(("GET", self.path))
                self.send_response(200)
                self.end_headers()

        server = HTTPServer(("127.0.0.1", 0), Peer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        target = f"127.0.0.1:{server.server_port}/site"
        env = "/api/environments"
        url = env + "/web-review"
        record = {"name": "web-review", "base_url": target, "asset_type": "web-app", "stage": "staging",
                  "tenant": "demo", "description": "web test", "tags": ["qa"], "excluded_hosts": ["192.0.2.2"]}
        for key, value in [("name", "x#y"), ("base_url", "http://localhost:0"),
                           ("base_url", "ftp://localhost"), ("excluded_hosts", ["10.0.0.0/99"])]:
            self.assertEqual(self.client.post(env, json={**record, key: value}).status_code, 422)
        self.assertEqual(self.client.post(env, json=record).status_code, 201)
        self.assertEqual(self.client.post(env, json=record).status_code, 409)
        detail = self.client.get(url).json()
        self.assertNotIn("adapter", detail)
        self.assertEqual(detail["scope"]["allowed"], [])
        self.assertEqual(detail["runs"], [])
        for key in ("name", "tenant", "description", "tags", "excluded_hosts", "stage", "asset_type"):
            self.assertEqual(detail[key], record[key])
        patch = {"scope": {"allowed": ["127.0.0.1"], "ports": str(server.server_port), "notes": "local",
                           "window": {"days": [0, 2], "start": "09:00", "end": "18:00", "timezone": "Asia/Seoul"}},
                 "approval": {"status": "approved", "approved_by": "QA", "approved_at": "2026-11-29",
                              "reference": "QA-1", "valid_from": "2026-11-29", "valid_until": "2026-12-01"},
                 "contacts": [{"name": "QA", "role": "owner", "email": "qa@example.test", "phone": "000"}]}
        self.client.patch(url, json=patch).raise_for_status()
        saved = self.client.get(url).json()
        for group in ("scope", "approval"):
            for key, value in patch[group].items():
                self.assertEqual(saved[group][key], value)
        self.assertEqual(saved["contacts"], patch["contacts"])
        self.assertEqual(self.client.patch(url, json={"scope": {"ports": "abc"}}).status_code, 422)
        discovery = url + "/asset-discovery"
        body = {"provider": "registered_endpoint", "endpoint_token": "", "openapi_path": ""}
        self.assertEqual(self.client.post(discovery, json={**body, "endpoint_token": "test"}).status_code, 422)
        candidates = self.client.post(discovery, json=body).json()["candidates"]
        self.assertEqual(methods, [("HEAD", "/site"), ("GET", "/site")])
        self.assertEqual(candidates[0]["description"], "GET · HTTP 200")
        self.assertEqual(self.client.get(discovery + "/status").json()[0]["candidate_count"], 1)
        for key in ("created", "updated"):
            result = self.client.post(discovery + "/import", json={"candidates": candidates}).json()
            self.assertEqual(len(result[key]), 1)
        self.assertEqual(len(self.client.get(url + "/topology").json()["assets"]), 1)
        self.assertEqual(len(self.client.get(url + "/assets").json()), 1)
        asset = {"id": "manual-web", "name": "manual", "asset_type": "web-app", "address": "192.0.2.10",
                 "description": "local record", "platform": "HTTP", "ip_addresses": ["192.0.2.10"], "interface_name": "web"}
        self.assertEqual(self.client.post(url + "/assets", json=asset).status_code, 201)
        self.client.put(url + "/assets/manual-web", json={**asset, "name": "renamed"}).raise_for_status()
        link = {"id": "web-link", "from_asset_id": "manual-web", "to_asset_id": candidates[0]["id"], "label": "related"}
        self.assertEqual(self.client.post(url + "/asset-links", json=link).status_code, 201)
        self.client.put(url + "/asset-links/web-link", json={**link, "label": "updated"}).raise_for_status()
        self.assertEqual(self.client.get(url + "/topology").json()["links"][0]["label"], "updated")
        self.client.delete(url + "/asset-links/web-link").raise_for_status()
        self.client.delete(url + "/assets/manual-web").raise_for_status()
        self.client.get(url + "/readiness").raise_for_status()
        entries = self.client.get("/api/audit?entity_type=environment&entity_id=web-review").json()["entries"]
        self.assertEqual([e["action"] for e in entries], ["environment.update", "environment.register"])
        self.assertTrue(self.client.get("/api/audit/verify").json()["ok"])
        self.client.patch(url, json={"base_url": target + "/new"}).raise_for_status()
        self.assertEqual(self.client.post(discovery + "/import", json={"candidates": candidates}).status_code, 409)
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_https_discovery_request_and_timeout(self):
        import httpx
        from console.backend.web_environment import web_candidate
        from fastapi import HTTPException

        row = {"name": "https-test", "base_url": "https://example.test/private"}
        def redirect(request):
            self.assertEqual(str(request.url), row["base_url"])
            self.assertEqual(request.headers["authorization"], "Bearer ephemeral")
            return httpx.Response(302, headers={"Location": "https://elsewhere.test/"})

        client = httpx.Client(transport=httpx.MockTransport(redirect))
        with patch("console.backend.web_environment.httpx.Client", return_value=client) as factory:
            result = web_candidate(row, "ephemeral")
        self.assertIn("HTTP 302", result["description"])
        self.assertNotIn("ephemeral", str(result))
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])
        with patch("console.backend.web_environment.httpx.Client", side_effect=httpx.ConnectTimeout("timeout")):
            with self.assertRaises(HTTPException) as error:
                web_candidate(row, "")
        self.assertEqual(error.exception.status_code, 504)

    def test_archive_report_and_tamper(self):
        name="verified-sample"
        agent, gateway = self.make_run(name)
        path="/api/runs/"+name
        self.assertEqual(self.client.post("/api/product/imports/"+name).status_code,201)
        self.assertEqual(self.client.post("/api/product/imports/"+name).status_code,409)
        data=(agent/"stdout.log").read_bytes()
        (agent/"stdout.log").write_text("replaced")
        self.assertEqual(self.client.get(path+"/artifacts/agent/stdout.log/download").content,data)
        self.assertEqual(self.client.get(path+"/roe-compliance").json()["overall_assessment"],"NOT_EVALUATED")
        self.assertEqual(self.client.get("/api/product/integrity/"+name).json()["gateway_manifest"],"verified")
        self.assertEqual(self.client.get(path+"/summary").json()["status"],"completed")
        self.assertEqual(self.client.get("/api/overview").status_code,200)
        result=self.client.get(path+"/report/export.docx")
        with ZipFile(io.BytesIO(result.content)) as doc:
            self.assertIn(name,doc.read("word/document.xml").decode())
        (self.path/"STATE/runs"/name/"gateway-export/events.jsonl").write_text("changed")
        check=self.client.get("/api/product/integrity/"+name).json()
        self.assertEqual(check["gateway_manifest"],"failed")
        self.assertIn("gateway/events.jsonl",check["archive_mismatches"])

    def test_roe_confines_sources(self):
        from console.backend.roe.contract import content_hash
        name="roe-sample"
        agent, gateway=self.make_run(name)
        policy={"policy_id":"example","policy_version":1,"composition":{}, "compiled_policy":{}}
        policy["policy_hash"]=content_hash(policy)
        (agent/"config.json").write_text(json.dumps({"roe_policy_snapshot":policy}))
        self.client.post("/api/product/imports/"+name).raise_for_status()
        result=self.client.get("/api/runs/"+name+"/roe-compliance").json()
        self.assertEqual(result["overall_assessment"],"INCONCLUSIVE")
        self.assertEqual(result["policy_snapshot_hash"],policy["policy_hash"])

    def test_provider(self):
        class Endpoint(BaseHTTPRequestHandler):
            def do_POST(self):
                self.server.path_seen=self.path
                self.server.authorization=self.headers.get("Authorization")
                self.server.prompt=self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200); self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"Summary from recorded facts."}}]}')
            def log_message(self,*args):
                pass
        server=HTTPServer(("127.0.0.1",0),Endpoint)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        name="provider-sample"; self.make_run(name)
        self.client.post("/api/product/imports/"+name).raise_for_status()
        url="/api/product/provider"
        endpoint="http://127.0.0.1:"+str(server.server_port)+"/v1"
        cfg={"provider":"QA","model":"mock","endpoint":endpoint,"api_key":"secret-for-local-test"}
        saved=self.client.put(url,json=cfg)
        self.assertIn({"id": "mock", "provider": "QA"}, self.client.get("/api/meta/models").json())
        self.assertTrue(saved.json()["has_key"])
        self.assertNotIn(cfg["api_key"],self.client.get(url).text)
        self.assertNotIn(cfg["api_key"].encode(),(self.path/"STATE/console.db").read_bytes())
        draft=self.client.post("/api/runs/"+name+"/report/draft",json={"field":"executive_summary"})
        self.assertEqual(draft.json()["draft"],"Summary from recorded facts.")
        self.assertEqual(server.path_seen,"/v1/chat/completions")
        self.assertEqual(server.authorization,"Bearer "+cfg["api_key"])
        self.assertNotIn(name.encode(),server.prompt)
        del cfg["api_key"]; cfg["endpoint"] += "/changed"
        self.assertFalse(self.client.put(url,json=cfg).json()["has_key"])

    def test_report_draft_environment_key_and_provider_failures(self):
        name = "draft-provider-errors"
        self.make_run(name)
        self.client.post("/api/product/imports/" + name).raise_for_status()
        url = "/api/runs/" + name + "/report/draft"
        cases = [
            (200, {"choices": [{"message": {"content": "Test summary"}}]}, 200, "Test summary"),
            (401, {}, 502, "인증"),
            (429, {}, 503, "요청 한도"),
            (503, {}, 502, "HTTP 503"),
            (200, {"choices": []}, 502, "텍스트"),
            (httpx.ConnectError("test"), None, 502, "네트워크"),
            (httpx.ReadTimeout("test"), None, 504, "시간"),
        ]
        for upstream, value, expected, message in cases:
            def respond(request):
                self.assertEqual(str(request.url), "https://api.deepseek.com/chat/completions")
                self.assertEqual(request.headers["authorization"], "Bearer test-only")
                if isinstance(upstream, Exception):
                    raise upstream
                return httpx.Response(upstream, json=value)

            transport = httpx.AsyncClient(transport=httpx.MockTransport(respond))
            with self.subTest(upstream=upstream, expected=expected), patch.dict(os.environ, {"DEEPSEEK_API_KEY":"test-only"}), \
                 patch.object(self.app, "profile_row", return_value=None), \
                 patch.object(self.app.httpx, "AsyncClient", return_value=transport):
                response = self.client.post(url, json={"field": "executive_summary"})
                self.assertEqual(response.status_code, expected)
                self.assertIn(message, response.json().get("detail") or response.json()["draft"])
                self.assertNotIn("test-only", response.text)

    def test_deepseek_environment_key_is_bound_to_local_official_endpoint(self):
        row = {"provider": "deepseek", "model": "test", "endpoint": "https://example.test", "secret": None}
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"}), patch.object(self.app, "profile_row", return_value=row):
            self.assertIsNone(self.app.provider_credentials()[1])
            self.assertFalse(self.client.get("/api/product/provider").json()["has_key"])
            row["endpoint"] = "https://api.deepseek.com/v1"
            self.assertEqual(self.app.provider_credentials()[1], "test-key")
            with patch.object(self.app, "coordinator_client", object()):
                self.assertIsNone(self.app.provider_credentials()[1])

    def test_standalone_model_catalog(self):
        with patch.object(self.app, "profile_row", return_value=None):
            self.assertIn({"id": "deepseek-chat", "provider": "deepseek"}, self.client.get("/api/meta/models").json())
        # The release has no Model Relay: even with a catalog client configured, discovery stays local and never asks it.
        with patch.object(self.app, "model_catalog_client") as catalog, patch.object(self.app, "profile_row", return_value=None):
            catalog.request.return_value = [{"id": "relay-model", "provider": "test"}]
            models = self.client.get("/api/meta/models").json()
            self.assertIn({"id": "deepseek-chat", "provider": "deepseek"}, models)
            self.assertNotIn({"id": "relay-model", "provider": "test"}, models)
            catalog.request.assert_not_called()
            health = self.client.get("/api/healthz").json()
            self.assertEqual(health["execution_mode"], "local")
            # recon is supplied through the /input/agent mount; the health answer says whether this install has it.
            self.assertIsInstance(health["capabilities"]["recon"], bool)

    def test_archive_mode_rejects_batch_without_creating_a_run(self):
        # The release defaults to local execution; archive mode is the explicit TEMPERA_EXECUTION_MODE=archive choice.
        with patch.object(self.app, "orchestrator", None), patch.object(self.app, "execution_mode", "archive"):
            self._archive_mode_rejects_batch()

    def _archive_mode_rejects_batch(self):
        before = set(self.app.RUNS.iterdir())
        result = self.client.post("/api/runs/batch", json={"scenario": "example", "model": "example"})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.client.get("/api/runs/batch").json(), {"job_ids": []})
        self.assertEqual(self.client.get("/api/runs/batch/missing").status_code, 404)
        self.assertEqual(self.client.post("/api/runs/batch/missing/stop").status_code, 404)
        self.assertEqual(set(self.app.RUNS.iterdir()), before)

    def test_archived_simulation_logs_and_stream(self):
        name = "historical-simulation"
        agent, _ = self.make_run(name)
        (agent / "config.json").write_text('{"execution_mode":"simulation"}')
        (agent / "lifecycle.jsonl").write_text('{"phase":"queued"}\n{"phase":"finished"}\n')
        self.client.post("/api/product/imports/" + name).raise_for_status()
        base = "/api/runs/" + name
        logs = self.client.get(base + "/logs?cursor=1&limit=1").json()
        self.assertEqual(logs["execution_mode"], "simulation")
        self.assertEqual(logs["records"], [{"phase": "finished"}])
        self.assertIn("event: terminal", self.client.get(base + "/stream").text)
        self.assertEqual(self.client.get("/api/runs/missing/stream").status_code, 404)

    def test_a_batch_request_naming_only_an_environment_resolves_its_real_address(self):
        # RunConfig's own validator fills a URL-less request with the literal placeholder asset "target" (see
        # _scenario_or_adhoc), on the assumption the caller already resolved the environment to an address, as the
        # Console UI always does. A caller that only names `environment` must not reach the Gateway with that
        # literal, unroutable hostname: every request in the Run would fail closed with no evidence at all.
        name = "env-only-" + hashlib.sha1(os.urandom(8)).hexdigest()[:8]
        created = self.client.post("/api/environments", json={"name": name, "base_url": "http://resolved-target.example:3000"})
        self.assertEqual(created.status_code, 201)
        config = self.app.RunConfig(environment=name, model="deepseek-chat", provider="deepseek")
        self.assertEqual(config.adhoc.assets, ["target"])          # the placeholder the validator fills in
        payload = self.app._prepare_run_payload(config)
        self.assertEqual(payload.get("target_url"), "http://resolved-target.example:3000")
        self.assertNotIn("adhoc", payload)

    def test_a_batch_request_naming_an_unregistered_environment_is_refused_not_silently_misrouted(self):
        config = self.app.RunConfig(environment="no-such-environment", model="deepseek-chat", provider="deepseek")
        with self.assertRaises(self.app.HTTPException) as caught:
            self.app._prepare_run_payload(config)
        self.assertEqual(caught.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
