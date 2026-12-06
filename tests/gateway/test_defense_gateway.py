"""Exercise the Console-to-Gateway replay contract over its deployment transport."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from tests.console import test_product
@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "requires Unix domain sockets")
class ReplayGatewayIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mode = patch.dict(os.environ, TEMPERA_EXECUTION_MODE="archive")
        mode.start()
        cls.addClassCleanup(mode.stop)
        test_product.Product.setUpClass.__func__(cls)

    def test_console_round_trip(self):
        exports = self.path / "observations"
        exports.mkdir()
        uds = str(self.path / "gateway.sock")
        child = subprocess.Popen([
            sys.executable, "-B", "-c",
            "import sys, uvicorn; from pathlib import Path; from tempera_gateway import service; "
            "service.EXPORTS = Path(sys.argv[1]); "
            "uvicorn.run(service.app, uds=sys.argv[2], log_level='warning')",
            str(exports), uds,
        ])
        try:
            with httpx.Client(transport=httpx.HTTPTransport(uds=uds), timeout=2) as gateway:
                for _ in range(100):
                    self.assertIsNone(child.poll(), "Gateway exited before startup")
                    if not Path(uds).is_socket():
                        time.sleep(.05)
                        continue
                    try:
                        if gateway.get("http://gateway/health").json()["ready"]:
                            break
                    except httpx.TransportError:
                        time.sleep(.05)
                else:
                    self.fail("Gateway socket was not ready")

            self.assertEqual(self.client.get("/api/healthz").json()["execution_mode"], "archive")
            # The static replay form was removed from the product page (d4cdd92); the Console shell is served and the
            # replay contract below is exercised through its API.
            self.assertIn('<div id="root">', self.client.get("/product/").text)
            path = "/api/product/defense-replays"
            run_id = str(uuid4())
            url = path + "/" + run_id
            body = {
                "rule": json.dumps({"version": 1, "all": [{"field": "level", "op": "eq", "value": "warn"}]}),
                "target_logs": '{"level":"warn"}\n', "control_logs": '{"level":"info"}\n',
            }
            with patch.dict(os.environ, TEMPERA_GATEWAY_SOCKET=uds):
                res = self.client.put(url, json=body)
                res.raise_for_status()
                receipt = res.json()
                self.assertEqual((receipt["status"], receipt["exit_code"]), ("completed", 0))
                self.assertEqual(receipt["result"]["evaluation"]["verdict"], "pass")
                self.assertEqual(receipt["inputs"], receipt["result"]["sources"])
                for field, value in body.items():
                    self.assertEqual(receipt["inputs"][field]["sha256"], hashlib.sha256(value.encode()).hexdigest())
                self.assertEqual(self.client.get(url).json(), receipt)
                self.assertEqual(self.client.get(path).json()[0]["run_id"], run_id)
                self.assertEqual(self.client.put(url, json=body).json(), receipt)
                self.assertEqual(self.client.put(url, json={**body, "control_logs": "[]"}).status_code, 409)
            with closing(sqlite3.connect(exports / "defense-replays.sqlite3")) as db:
                stored = db.execute("SELECT run_id, status, result FROM replays").fetchall()
            self.assertEqual(len(stored), 1)
            self.assertEqual(stored[0][:2], (run_id, "completed"))
            self.assertEqual(json.loads(stored[0][2]), receipt["result"])
        finally:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
