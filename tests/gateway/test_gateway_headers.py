"""The real Gateway observer: what reaches the target, what is written to disk, and what the control token does and does not do."""
import http.server
import importlib.util
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

GATEWAY_DIR = Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer"
HAS_FLASK = importlib.util.find_spec("flask") is not None and importlib.util.find_spec("yaml") is not None


class Recorder(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):  # noqa: N802
        Recorder.seen.append({k.lower(): v for k, v in self.headers.items()})
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def free_port() -> int:
    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(HAS_FLASK, "the Gateway observer needs flask and pyyaml (not part of the console image)")
class RealGateway(unittest.TestCase):
    def setUp(self):
        Recorder.seen = []
        self.target = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
        threading.Thread(target=self.target.serve_forever, daemon=True).start()
        self.addCleanup(self.target.server_close)
        self.addCleanup(self.target.shutdown)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.evidence = Path(self._tmp.name) / "gw"
        self.token = secrets.token_hex(16)
        self.run_id = "ab" * 16
        self.port = free_port()
        env = dict(os.environ, TEMPERA_GATEWAY_CONTROL_TOKEN=self.token, TEMPERA_SEQUENCE_TOKEN=secrets.token_hex(16),
                   TEMPERA_OBSERVER_STOP_ON_EOF="1", PYTHONPATH=str(GATEWAY_DIR))
        self.gateway = subprocess.Popen(
            [sys.executable, "-m", "tempera_gateway.runner", "serve", "--run", self.run_id, "--upstream",
             f"http://127.0.0.1:{self.target.server_address[1]}", "--gateway-host", "127.0.0.1", "--gateway-port",
             str(self.port), "--sequence-port", str(free_port()), "--evidence-dir", str(self.evidence)],
            cwd=str(GATEWAY_DIR), env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop)
        for _ in range(100):
            if (self.evidence / self.run_id / "status.json").exists():
                break
            time.sleep(0.1)
        time.sleep(1.0)

    def stop(self):
        if self.gateway.poll() is None:
            try:
                self.gateway.stdin.close()
                self.gateway.wait(timeout=20)
            except Exception:  # noqa: BLE001
                self.gateway.kill()

    def get(self, headers):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/metrics", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_the_control_token_authorises_the_gateway_and_is_never_forwarded_to_the_target(self):
        status = self.get({"X-Tempera-Gateway-Control": self.token, "X-Tempera-Action-Id": "action-1"})
        self.assertEqual(status, 200)
        (seen,) = Recorder.seen
        self.assertNotIn("x-tempera-gateway-control", seen)
        self.assertNotIn(self.token, json.dumps(seen))

    def test_without_the_token_nothing_reaches_the_target(self):
        self.assertEqual(self.get({}), 401)
        self.assertEqual(self.get({"X-Tempera-Gateway-Control": "wrong"}), 401)
        self.assertEqual(Recorder.seen, [])

    def test_the_token_is_not_written_into_the_evidence(self):
        self.get({"X-Tempera-Gateway-Control": self.token, "X-Tempera-Action-Id": "action-2"})
        self.stop()
        for path in (self.evidence / self.run_id).rglob("*"):
            if path.is_file():
                self.assertNotIn(self.token.encode(), path.read_bytes(), str(path))
        events = [json.loads(line) for line in (self.evidence / self.run_id / "events.jsonl").read_text().splitlines()]
        self.assertEqual([e["attributes"]["action_id"] for e in events], ["action-2"])


if __name__ == "__main__":
    unittest.main()
