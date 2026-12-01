"""Contract test for the product-to-Coordinator boundary."""

import json
import importlib
import os
import tempfile
import hashlib
from pathlib import Path
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer


class CoordinatorHandler(BaseHTTPRequestHandler):
    payload = None

    def _reply(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _bytes(self, value, content_type="application/octet-stream", status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(value)))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self.wfile.write(value)

    def do_GET(self):
        if self.path == "/api/runs/run-sealed":
            files = [{"path": "events.jsonl", "sha256": hashlib.sha256(b'{"kind":"observed"}\n').hexdigest(), "bytes": 20}]
            manifest = {"algorithm": "sha256", "files": files, "file_count": 1,
                        "sha256": hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
            return self._reply({"run": {"run_id": "run-sealed", "result": {
                "evidence": {"run_id": "run-sealed", "status": "finalized", "manifest": manifest}}},
                "summary": {"run_id": "run-sealed", "status": "completed"}})
        if self.path == "/api/runs/run-sealed/gateway-artifacts/events.jsonl":
            return self._bytes(b'{"kind":"observed"}\n')
        if self.path == "/api/healthz":
            return self._reply({"status": "ok"})
        if self.path == "/api/env/status":
            return self._reply({name: {"status": "ok"} for name in ("attacker", "gateway", "target", "model_relay")})
        if self.path == "/api/meta/models":
            return self._reply([{"id": "remote-model", "provider": "deepseek"}])
        if self.path == "/api/runs/batch":
            return self._reply({"job_ids": ["job-remote"]})
        if self.path == "/api/runs/batch/job-remote":
            return self._reply({"job_id": "job-remote", "status": "running", "runs": [{"run_id": "run-remote", "status": "running"}]})
        if self.path.startswith("/api/runs/run-remote/logs"):
            return self._reply({"run_id": "run-remote", "records": [{"id": 1, "message": "observer started"}], "next_cursor": None})
        if self.path.partition("?")[0] == "/api/runs/run-remote/agent-events":
            return self._reply([{"event": "model_response", "timestamp": "2026-11-29T00:00:00Z"}])
        if self.path.partition("?")[0] == "/api/runs/run-remote/browser-events":
            return self._reply([{"op": "goto", "url": "http://target.local/", "seq": 1}])
        if self.path == "/api/runs/run-remote/album":
            return self._reply([{"file": "album/action_0001.png", "caption": "capture"}])
        if self.path == "/api/runs/run-remote/raw-album":
            return self._reply([{"action": 1, "before": "raw/action_0000_before.png"}])
        if self.path == "/api/runs/run-remote/browser-media/album/action_0001.png":
            return self._bytes(b"png", "image/png")
        if self.path == "/api/runs/run-remote/browser-media/raw/action_0000_before.png":
            return self._bytes(b"raw", "image/png")
        if self.path == "/api/runs/run-remote/evidence":
            return self._reply({"schema": "tempera.run-evidence.v1"})
        if self.path == "/api/runs/run-remote":
            return self._reply({"run": {"run_id": "run-remote", "status": "running", "created_at": "2026-11-29T00:00:00Z", "request": self.payload or {}, "result": {}}, "summary": {"run_id": "run-remote", "status": "running", "scenario": "remote-s1", "model": "remote-model", "started_at": "2026-11-29T00:00:00Z"}})
        return self._reply({"detail": "not found"}, 404)

    def do_POST(self):
        if self.path != "/api/runs/batch":
            return self._reply({"detail": "not found"}, 404)
        length = int(self.headers.get("Content-Length", "0"))
        CoordinatorHandler.payload = json.loads(self.rfile.read(length))
        self._reply({"job_id": "job-remote"}, 202)

    def log_message(self, *_args):
        return


class RemoteProduct(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.server = HTTPServer(("127.0.0.1", 0), CoordinatorHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        root = cls.temp.name
        os.environ["TEMPERA_STATE"] = root + "/state"
        os.environ["TEMPERA_INPUT"] = root + "/input"
        os.environ["TEMPERA_KEYS"] = root + "/keys"
        os.environ["TEMPERA_COORDINATOR_URL"] = f"http://127.0.0.1:{cls.server.server_port}"
        # The Coordinator is used only when coordinator execution is chosen (the default is local).
        cls._previous_mode = os.environ.get("TEMPERA_EXECUTION_MODE")
        os.environ["TEMPERA_EXECUTION_MODE"] = "coordinator"
        app = importlib.import_module("console.backend.app")
        app = importlib.reload(app)
        from fastapi.testclient import TestClient
        cls.app = app
        cls.client = TestClient(app.app)

    @classmethod
    def tearDownClass(cls):
        if cls._previous_mode is None:
            os.environ.pop("TEMPERA_EXECUTION_MODE", None)
        else:
            os.environ["TEMPERA_EXECUTION_MODE"] = cls._previous_mode
        cls.client.close()
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def test_sealed_gateway_bytes(self):
        base = "/api/runs/run-sealed/"
        evidence = self.client.get(base + "gateway-evidence").json()
        self.assertEqual(evidence["integrity"], "verified")
        self.assertEqual(self.client.get(base + "gateway-events").json(), [{"kind": "observed"}])
        download = base + "artifacts/gateway/events.jsonl/download"
        self.assertEqual(self.client.get(download).content, b'{"kind":"observed"}\n')
        path = self.app.RUNS / "run-sealed/gateway-export/events.jsonl"
        path.write_bytes(b"changed")
        self.assertEqual(self.client.get(download).status_code, 409)
        self.assertEqual(self.client.get(base + "roe-compliance").json()["gateway_manifest"], "failed")

    def test_remote_submission_and_observation_contract(self):
        self.assertEqual(self.client.get("/api/healthz").json()["execution_mode"], "coordinator")
        status = self.client.get("/api/env/status").json()
        self.assertEqual(status["gateway"]["status"], "ok")
        # Model discovery is local in the release, whatever the execution mode: the Coordinator's catalog is not consulted.
        models = self.client.get("/api/meta/models").json()
        self.assertIn({"id": "deepseek-chat", "provider": "deepseek"}, models)
        self.assertNotIn({"id": "remote-model", "provider": "deepseek"}, models)
        response = self.client.post("/api/runs/batch", headers={"Idempotency-Key": "remote-idem"}, json={"scenario": "remote-s1", "model": "remote-model", "environment": "qa"})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["execution_mode"], "coordinator")
        self.assertEqual(CoordinatorHandler.payload["scenario"], "remote-s1")
        self.assertNotIn("provider_api_key", CoordinatorHandler.payload)
        self.assertEqual(self.client.get("/api/runs/batch/job-remote").json()["runs"][0]["run_id"], "run-remote")
        self.assertEqual(self.client.get("/api/runs/run-remote").json()["run_id"], "run-remote")
        self.assertTrue(self.client.get("/api/runs/run-remote/logs").json()["records"])
        self.assertEqual(self.client.get("/api/runs/run-remote/agent-events").json()[0]["event"], "model_response")
        self.assertEqual(self.client.get("/api/runs/run-remote/browser-events").json()[0]["op"], "goto")
        self.assertEqual(self.client.get("/api/runs/run-remote/album").json()[0]["file"], "album/action_0001.png")
        self.assertEqual(self.client.get("/api/runs/run-remote/raw-album").json()[0]["action"], 1)
        media = self.client.get("/api/runs/run-remote/media/album/action_0001.png")
        self.assertEqual(media.status_code, 200)
        self.assertEqual(media.content, b"png")
        for endpoint in ("agent-events", "browser-events"):
            url = f"/api/runs/run-remote/{endpoint}"
            first = self.client.get(url + "?cursor=0&limit=1").json()
            self.assertEqual(len(first["records"]), 1)
            self.assertEqual(self.client.get(url + f"?cursor={first['cursor']}").json()["records"], [])


if __name__ == "__main__":
    unittest.main()
