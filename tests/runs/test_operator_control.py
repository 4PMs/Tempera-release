"""Local Console writes require the official launcher control session."""
import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


class LocalConsoleAccess(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        for setting in ("STATE", "INPUT", "KEYS"):
            os.environ["TEMPERA_" + setting] = str(root / setting)
        import importlib, sys
        os.environ["TEMPERA_CONTROL_GATE"] = "on"      # the gate is opt-in; this class tests it
        from console.backend import app
        app = importlib.reload(sys.modules["console.backend.app"])
        os.environ.pop("TEMPERA_CONTROL_GATE", None)
        cls.addClassCleanup(lambda: importlib.reload(sys.modules["console.backend.app"]))
        cls.app = app.app

    def client(self):
        return TestClient(self.app, base_url="http://localhost")

    def test_writes_require_a_launcher_session(self):
        with self.client() as client:
            response = client.post("/api/environments", json={})
            self.assertEqual(response.status_code, 403)

    def test_cross_site_writes_are_still_refused(self):
        with self.client() as client:
            response = client.post("/api/environments", json={}, headers={"Origin": "http://evil.example"})
            self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
