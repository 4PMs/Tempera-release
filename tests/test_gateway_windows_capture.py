from contextlib import ExitStack
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import unittest
from urllib.request import Request, urlopen
from uuid import uuid4

import yaml
from fastapi.testclient import TestClient

from gateway_controller.tempera_gateway_controller.app import create_app
from gateway_controller.tempera_gateway_controller.main import build_controller


@unittest.skipUnless(os.name == "nt" and os.getenv("TEMPERA_TEST_NPCAP") == "1",
                     "requires an explicitly enabled Windows loopback capture")
class WindowsSessionCapture(unittest.TestCase):
    def test_http_capture_and_finalize(self):
        self.check_session("finalize")

    def test_http_capture_and_abort(self):
        self.check_session("abort")

    def check_session(self, close_action):
        configs = Path("deployment/tempera-gateway-controller/config")
        run_id = "win-session-" + uuid4().hex[:12]
        base = Path("tests/artifacts/gateway").resolve() / run_id
        base.mkdir(parents=True)
        document = yaml.safe_load((configs / "controller.windows.yaml").read_text())
        gateway = yaml.safe_load((configs / "gateway.windows.yaml").read_text())
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            gateway["observers"]["sequence"]["port"] = sock.getsockname()[1]
        (base / "observer.yaml").write_text(yaml.safe_dump(gateway))
        document["observer"]["config_path"] = "observer.yaml"
        document["observer"]["command"][0] = sys.executable
        document["observer"]["command"].extend(["--gateway-port", "0"])
        document.update(state_db="state.db", evidence_root="runs")

        class Health(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

        with ThreadingHTTPServer(("127.0.0.1", 0), Health) as target, ExitStack() as cleanup:
            port = target.server_port
            document["dumpcap"]["bpf"] = [f"host 127.0.0.1 and tcp port {port}"]
            config_path = base / "controller.yaml"
            config_path.write_text(yaml.safe_dump(document))
            config, controller = build_controller(config_path)
            client = TestClient(create_app(controller, default_interface=config.default_interface,
                                           default_bpf=config.default_bpf))
            threading.Thread(target=target.serve_forever, daemon=True).start()
            cleanup.callback(target.shutdown)
            with client:
                route = "/api/observer/sessions"
                started = client.post(route, json={"run_id": run_id, "upstream": f"http://127.0.0.1:{port}"})
                started.raise_for_status()
                session = started.json()
                try:
                    request = Request(session["gateway_url"] + "/health/" + run_id,
                                      headers={"X-Tempera-Gateway-Control": session["gateway_control_token"]})
                    with urlopen(request, timeout=4) as response:
                        self.assertEqual(response.read(), b"ok")
                finally:
                    closed = client.post(f"{route}/{run_id}/{close_action}")
                closed.raise_for_status()
                result = closed.json()
                self.assertEqual(result["status"], "finalized", result["warnings"])
                self.assertEqual(client.post(f"{route}/{run_id}/abort").json(), result)
        evidence = Path(result["artifact_path"])
        self.assertEqual(json.loads((evidence / "status.json").read_text())["state"], "stopped")
        packet_file = evidence / "traffic.pcapng"
        files = json.loads((evidence / "manifest.json").read_text())["files"]
        entry = next(item for item in files if item["path"] == packet_file.name)
        self.assertEqual(entry["sha256"], hashlib.sha256(packet_file.read_bytes()).hexdigest())
        tshark = Path(config.dumpcap_executable).with_name("tshark.exe")
        fields = subprocess.check_output([tshark, "-n", "-r", packet_file, "-d", f"tcp.port=={port},http",
                                          "-T", "fields", "-e", "http.request.uri", "-e", "http.response.code"])
        self.assertIn(("/health/" + run_id).encode(), fields)
        self.assertIn(b"200", fields)
