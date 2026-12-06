"""The requests-per-second ceiling of an approved RoE is enforced by the real Gateway, measured where it matters: at the target.

The Console writes `max_requests_per_second` into the Run (min of the RoE ceiling and the Run's own value) and the Gateway paces every request
it forwards. This starts the real Gateway process in front of a recording target, sends a burst, and reads the arrival times at the target."""
import http.server
import importlib.util
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

GATEWAY_DIR = Path(__file__).resolve().parents[2] / "apps" / "gateway" / "observer"
HAS_FLASK = importlib.util.find_spec("flask") is not None and importlib.util.find_spec("yaml") is not None


class Arrivals(http.server.BaseHTTPRequestHandler):
    times: list = []

    def do_GET(self):  # noqa: N802
        Arrivals.times.append(time.monotonic())
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@unittest.skipUnless(HAS_FLASK, "the Gateway observer needs flask and pyyaml (not part of the console image)")
class RateCeiling(unittest.TestCase):
    def start_gateway(self, rate):
        Arrivals.times = []
        target = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Arrivals)
        threading.Thread(target=target.serve_forever, daemon=True).start()
        self.addCleanup(target.server_close)
        self.addCleanup(target.shutdown)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        token, run_id, port = secrets.token_hex(16), "cd" * 16, free_port()
        evidence = Path(temp.name) / "gw"
        env = dict(os.environ, TEMPERA_GATEWAY_CONTROL_TOKEN=token, TEMPERA_SEQUENCE_TOKEN=secrets.token_hex(16),
                   TEMPERA_OBSERVER_STOP_ON_EOF="1", PYTHONPATH=str(GATEWAY_DIR))
        argv = [sys.executable, "-m", "tempera_gateway.runner", "serve", "--run", run_id, "--upstream",
                f"http://127.0.0.1:{target.server_address[1]}", "--gateway-host", "127.0.0.1", "--gateway-port", str(port),
                "--sequence-port", str(free_port()), "--evidence-dir", str(evidence)]
        if rate:
            argv += ["--max-requests-per-second", str(rate)]
        gateway = subprocess.Popen(argv, cwd=str(GATEWAY_DIR), env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def stop():
            if gateway.poll() is None:
                try:
                    gateway.stdin.close()
                    gateway.wait(timeout=20)
                except Exception:  # noqa: BLE001
                    gateway.kill()
        self.addCleanup(stop)
        for _ in range(100):
            if (evidence / run_id / "status.json").exists():
                break
            time.sleep(0.1)
        time.sleep(1.0)
        return port, token

    def burst(self, port, token, count=8):
        def one(index):
            request = urllib.request.Request(f"http://127.0.0.1:{port}/p{index}",
                                             headers={"X-Tempera-Gateway-Control": token, "X-Tempera-Action-Id": f"a{index}"})
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=count) as pool:
            statuses = list(pool.map(one, range(count)))
        return statuses, time.monotonic() - started

    def test_a_burst_is_spread_to_the_ceiling_at_the_target(self):
        rate, count = 5, 8
        port, token = self.start_gateway(rate)
        statuses, _ = self.burst(port, token, count)
        self.assertEqual(statuses, [200] * count)                    # paced, never refused
        arrivals = sorted(Arrivals.times)
        self.assertEqual(len(arrivals), count)
        gaps = [later - earlier for earlier, later in zip(arrivals, arrivals[1:])]
        # every request reaches the target at least one interval after the one before it (allowing for scheduling jitter)
        self.assertGreaterEqual(min(gaps), 1 / rate * 0.6, gaps)
        self.assertGreaterEqual(arrivals[-1] - arrivals[0], (count - 1) / rate * 0.8)

    def test_without_a_ceiling_the_same_burst_is_not_slowed(self):
        port, token = self.start_gateway(None)
        _, elapsed = self.burst(port, token, 8)
        self.assertLess(elapsed, 8 / 5 * 0.6)                        # far less than the paced 1.4s the ceiling above needs


if __name__ == "__main__":
    unittest.main()
