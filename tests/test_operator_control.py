"""No sign-in, but the Agent cannot act as the operator. Steer, pause, resume, stop, approvals and the AI-approval switch need a
session that only the launcher's token can open, once, shortly after the Console starts. A process of the same user can read the
token from its environment, so spending it must make it worthless, and the session must not be computable from it."""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

TOKEN = "launcher-token-for-this-start"
RUN = "ab" * 16
CONTROLS = (("post", f"/api/runs/{RUN}/prompts", {"content": "x"}), ("post", f"/api/runs/{RUN}/pause", None),
            ("post", f"/api/runs/{RUN}/resume", None), ("post", f"/api/runs/{RUN}/stop", None),
            ("post", f"/api/runs/batch/{RUN}/stop", None), ("post", f"/api/runs/{RUN}/approval", {"step": 1, "accept": True}),
            ("post", f"/api/runs/{RUN}/aitl", {"enabled": True}))


class OperatorControl(unittest.TestCase):
    token = TOKEN
    gate_off = False

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        root = Path(cls.temp.name)
        keys = ("TEMPERA_STATE", "TEMPERA_INPUT", "TEMPERA_KEYS", "TEMPERA_CONTROL_TOKEN", "TEMPERA_CONTROL_GATE")
        saved = {key: os.environ.get(key) for key in keys}
        # registered first, so it runs last: the module goes back to the ungated development state the other tests use
        cls.addClassCleanup(lambda: (os.environ.__setitem__("TEMPERA_CONTROL_GATE", "off"), importlib.reload(sys.modules["console.backend.app"])))
        cls.addClassCleanup(lambda: [os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None) for k, v in saved.items()])
        for setting in ("STATE", "INPUT", "KEYS"):
            os.environ["TEMPERA_" + setting] = str(root / setting)
        os.environ.pop("TEMPERA_CONTROL_TOKEN", None)
        os.environ.pop("TEMPERA_CONTROL_GATE", None)
        if cls.token:
            os.environ["TEMPERA_CONTROL_TOKEN"] = cls.token
        if cls.gate_off:
            os.environ["TEMPERA_CONTROL_GATE"] = "off"
        loaded = sys.modules.get("console.backend.app")
        cls.app = importlib.reload(loaded) if loaded else importlib.import_module("console.backend.app")

    def client(self):
        return TestClient(self.app.app, base_url="http://localhost")

    def refused(self, client):
        for method, path, body in CONTROLS:
            with self.subTest(path):
                self.assertEqual(getattr(client, method)(path, json=body).status_code, 403)

    def allowed(self, client):
        for method, path, body in CONTROLS:
            with self.subTest(path):
                # past the gate: whatever the route says about a Run that does not exist, it is not the 403 of the gate
                self.assertNotEqual(getattr(client, method)(path, json=body).status_code, 403)


class WithLauncherToken(OperatorControl):
    def setUp(self):
        self.app._CONTROL_STATE.update(token_spent=False, deadline=self.app.time.monotonic() + 600)
        self.app._CONTROL_SESSIONS.clear()

    def test_the_token_is_not_left_in_the_environment_for_child_processes(self):
        self.assertNotIn("TEMPERA_CONTROL_TOKEN", os.environ)

    def test_reading_needs_no_sign_in(self):
        with self.client() as client:
            for path in ("/api/healthz", "/api/runs", "/api/auth/me"):
                with self.subTest(path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn("www-authenticate", response.headers)

    def test_every_control_is_refused_without_a_session(self):
        with self.client() as client:
            self.refused(client)

    def test_a_wrong_token_or_a_guessed_cookie_gives_nothing(self):
        with self.client() as client:
            client.get("/api/healthz?control=wrong")
            client.cookies.set("tempera_control", TOKEN)
            self.refused(client)

    def test_the_token_cannot_be_turned_into_the_cookie(self):
        # what a process that read the token from the environment could try, without ever using the launcher URL
        import hashlib
        with self.client() as client:
            for guess in (TOKEN, hashlib.sha256(("tempera-control:" + TOKEN).encode()).hexdigest(), hashlib.sha256(TOKEN.encode()).hexdigest()):
                client.cookies.set("tempera_control", guess)
                self.refused(client)

    def test_the_launcher_url_opens_a_session_and_the_cookie_is_not_the_token(self):
        with self.client() as client:
            response = client.get(f"/api/healthz?control={TOKEN}", follow_redirects=False)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.headers["location"], "/api/healthz")
            cookie = response.headers["set-cookie"].lower()
            self.assertIn("httponly", cookie)
            self.assertIn("samesite=strict", cookie)
            self.assertNotIn(TOKEN, cookie)
            self.allowed(client)

    def test_the_token_works_once(self):
        with self.client() as first:
            first.get(f"/api/healthz?control={TOKEN}")
            self.allowed(first)
        # a process that read the token afterwards gets nothing, and the first browser keeps its session
        with self.client() as late:
            response = late.get(f"/api/healthz?control={TOKEN}", follow_redirects=False)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("set-cookie", response.headers)
            self.refused(late)

    def test_the_token_expires(self):
        self.app._CONTROL_STATE["deadline"] = self.app.time.monotonic() - 1
        with self.client() as client:
            response = client.get(f"/api/healthz?control={TOKEN}", follow_redirects=False)
            self.assertEqual(response.status_code, 200)
            self.refused(client)

    def test_a_cross_site_write_is_still_refused_with_the_session(self):
        with self.client() as client:
            client.get(f"/api/healthz?control={TOKEN}")
            response = client.post(f"/api/runs/{RUN}/stop", headers={"Origin": "http://evil.example"})
            self.assertEqual(response.status_code, 403)
            self.assertIn("외부 출처", response.json()["detail"])


class WithoutAnyToken(OperatorControl):
    token = None

    def test_the_controls_fail_closed(self):
        with self.client() as client:
            self.refused(client)
            client.get("/api/healthz?control=")
            client.get("/api/healthz?control=anything")
            self.refused(client)


class DevelopmentGate(OperatorControl):
    token = None
    gate_off = True

    def test_only_the_explicit_switch_opens_the_controls(self):
        with self.client() as client:
            self.allowed(client)


class EveryWriteIsBehindTheSession(OperatorControl):
    """Not a list somebody has to keep up to date: every route the application registers that changes something."""
    token = None

    def test_no_write_route_answers_without_a_session(self):
        import re
        checked = []
        for route in self.app.app.routes:
            methods = set(getattr(route, "methods", None) or ()) - {"GET", "HEAD", "OPTIONS"}
            path = getattr(route, "path", "")
            if not methods or not path.startswith("/api/"):
                continue
            url = re.sub(r"\{[^}]+\}", "x", path)
            with self.client() as client:
                for method in sorted(methods):
                    with self.subTest(f"{method} {path}"):
                        self.assertEqual(client.request(method, url, json={}).status_code, 403)
                        checked.append((method, path))
        # the table is read, not assumed: a missing or renamed router would otherwise pass this test with nothing in it
        self.assertGreater(len(checked), 50)
        for needle in ("/api/roe/{roe_id}/approve", "/api/environments", "/api/llm-providers", "/api/notifications/channels",
                       "/api/runs/batch", "/api/runs/{run_id}/approval", "/api/remediations/{remediation_id}/apply"):
            self.assertIn(needle, [path for _, path in checked])


@unittest.skipUnless(sys.platform.startswith("linux"), "PR_SET_DUMPABLE is Linux")
class ConsoleIsHiddenFromItsChildren(OperatorControl):
    token = None

    def test_the_console_is_not_dumpable(self):
        import ctypes
        # what keeps /proc/<pid>/environ and /proc/<pid>/mem of the Console away from the Agent, which runs as the same user
        self.assertTrue(self.app._CONTROL_HIDDEN)
        self.assertEqual(ctypes.CDLL(None).prctl(3, 0, 0, 0, 0), 0)  # PR_GET_DUMPABLE


if __name__ == "__main__":
    unittest.main()
