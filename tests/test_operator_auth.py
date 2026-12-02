"""The Console asks for the operator's password. Steer, pause, resume, stop, approvals and the AI-approval switch sit behind it, and
no process the Console starts can learn it."""
import base64
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

PASSWORD = "correct horse battery staple"


def basic(user, password):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


class OperatorAuth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        # registered first, so it runs last: the module goes back to its unauthenticated development state for the other tests
        cls.addClassCleanup(lambda: importlib.reload(sys.modules["console.backend.app"]))
        saved = {key: os.environ.get(key) for key in ("TEMPERA_STATE", "TEMPERA_INPUT", "TEMPERA_KEYS", "TEMPERA_OPERATOR_PASSWORD")}
        cls.addClassCleanup(lambda: [os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None) for k, v in saved.items()])
        for setting in ("STATE", "INPUT", "KEYS"):
            os.environ["TEMPERA_" + setting] = str(root / setting)
        os.environ["TEMPERA_OPERATOR_PASSWORD"] = PASSWORD
        loaded = sys.modules.get("console.backend.app")
        # one execution of the module reads (and removes) the password: reload an imported one, import a new one, never both
        cls.app = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")
        cls.client = TestClient(cls.app.app)
        cls.addClassCleanup(cls.client.close)

    def setUp(self):
        self.app._AUTH_FAILURES.clear()

    def test_the_password_is_not_left_in_the_environment_for_child_processes(self):
        self.assertNotIn("TEMPERA_OPERATOR_PASSWORD", os.environ)

    def test_only_the_health_probe_is_open(self):
        self.assertEqual(self.client.get("/api/healthz").status_code, 200)
        for path in ("/api/runs", "/api/auth/me", "/", "/api/environments"):
            with self.subTest(path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)
                self.assertIn("Basic", response.headers["www-authenticate"])

    def test_every_run_control_needs_the_operator(self):
        run = "ab" * 16
        for method, path, body in (("post", f"/api/runs/{run}/prompts", {"content": "x"}), ("post", f"/api/runs/{run}/pause", None),
                                   ("post", f"/api/runs/{run}/resume", None), ("post", f"/api/runs/{run}/stop", None),
                                   ("post", f"/api/runs/batch/{run}/stop", None),
                                   ("post", f"/api/runs/{run}/approval", {"step": 1, "accept": True}),
                                   ("post", f"/api/runs/{run}/aitl", {"enabled": True}), ("get", f"/api/runs/{run}/instructions", None)):
            with self.subTest(path):
                response = getattr(self.client, method)(path, **({"json": body} if body is not None else {}))
                self.assertEqual(response.status_code, 401)

    def test_the_right_credentials_get_in_and_wrong_ones_do_not(self):
        self.assertEqual(self.client.get("/api/auth/me", headers=basic("operator", PASSWORD)).status_code, 200)
        self.assertTrue(self.client.get("/api/auth/me", headers=basic("operator", PASSWORD)).json()["operator_auth"])
        for headers in (basic("operator", "wrong"), basic("admin", PASSWORD), basic("operator", ""), {"Authorization": "Basic !!!"},
                        {"Authorization": "Bearer " + PASSWORD}):
            with self.subTest(headers):
                self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 401)

    def test_a_run_control_with_credentials_reaches_the_control_not_the_login(self):
        response = self.client.post(f"/api/runs/{'ab' * 16}/pause", headers=basic("operator", PASSWORD))
        self.assertNotEqual(response.status_code, 401)   # 404: there is no such Run, which is the control answering

    def test_asking_without_credentials_does_not_use_up_the_attempts(self):
        for _ in range(30):                        # a browser's first request, and every page's resources before it signs in
            self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me", headers=basic("operator", PASSWORD)).status_code, 200)

    def test_repeated_failures_are_slowed_down_even_for_the_right_password(self):
        for _ in range(10):
            self.assertEqual(self.client.get("/api/auth/me", headers=basic("operator", "no")).status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me", headers=basic("operator", PASSWORD)).status_code, 429)


if __name__ == "__main__":
    unittest.main()
