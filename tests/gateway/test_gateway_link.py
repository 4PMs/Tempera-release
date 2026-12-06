import http.server
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import yaml

import requests

from tempera.agent.action_boundary import HttpAction, RawResponse, RequestsHttpTransport
from tempera.agent.gateway_link import (
    ACTION_ID_HEADER,
    CONTROL_HEADER,
    GATEWAY_UPSTREAM_STATUS_HEADER,
    GatewaySession,
    GatewayTransport,
    wrap_gateway_transport,
)
from tempera.agent.run_identity import requested_run_id

TOKEN_ENV = "TEST_GATEWAY_CONTROL_TOKEN"
TOKEN = "t0ken-for-this-test-only"


class Recorder(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):  # noqa: N802
        Recorder.seen.append({"path": self.path, "headers": dict(self.headers.items())})
        body = b"<html>ok</html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Wrapper(unittest.TestCase):
    def action(self, **values):
        return HttpAction(method="GET", url="http://127.0.0.1/x", reason="r", action_id="action-abc", **values)

    def test_session_adds_the_identification_headers_when_it_prepares_a_request(self):
        session = GatewaySession({ACTION_ID_HEADER: "action-abc", CONTROL_HEADER: TOKEN})
        prepared = session.prepare_request(requests.Request("GET", "http://127.0.0.1/x", headers={"Accept": "text/html"}))
        self.assertEqual((prepared.headers[ACTION_ID_HEADER], prepared.headers[CONTROL_HEADER], prepared.headers["Accept"]),
                         ("action-abc", TOKEN, "text/html"))
        self.assertNotIn(TOKEN, repr(session))

    def test_the_planner_still_cannot_send_these_headers_itself(self):
        # The allowlist in HttpActionPayload stays closed: only the infrastructure layer below it adds them.
        with self.assertRaises(ValueError):
            self.action(headers={CONTROL_HEADER: "x"}).validate()
        with self.assertRaises(ValueError):
            self.action(headers={ACTION_ID_HEADER: "x"}).validate()

    def test_missing_token_fails_closed_without_sending(self):
        os.environ.pop(TOKEN_ENV, None)
        transport = GatewayTransport(RequestsHttpTransport(), control_token_env=TOKEN_ENV)
        with patch.object(requests.Session, "request") as send, self.assertRaises(RuntimeError):
            transport(self.action())
        send.assert_not_called()

    def test_gateway_unavailable_marker_is_mapped_and_not_released_to_the_agent(self):
        with patch.dict(os.environ, {TOKEN_ENV: TOKEN}), \
             patch.object(RequestsHttpTransport, "__call__", return_value=RawResponse(
                 502, "text/plain", b"upstream unavailable",
                 headers=((GATEWAY_UPSTREAM_STATUS_HEADER, "unavailable"),),
             )):
            transport = GatewayTransport(RequestsHttpTransport(), control_token_env=TOKEN_ENV)
            raw = transport(self.action())
        self.assertEqual(raw.response_source, "gateway")
        self.assertEqual(raw.communication_status, "upstream_unavailable")
        self.assertNotIn(GATEWAY_UPSTREAM_STATUS_HEADER, dict(raw.headers or ()))

    def test_the_token_never_appears_in_the_representation(self):
        with patch.dict(os.environ, {TOKEN_ENV: TOKEN}):
            transport = GatewayTransport(RequestsHttpTransport(), control_token_env=TOKEN_ENV)
            self.assertNotIn(TOKEN, repr(transport))

    def test_only_an_explicit_enable_wraps(self):
        inner = RequestsHttpTransport()
        self.assertIs(wrap_gateway_transport({}, inner), inner)
        self.assertIs(wrap_gateway_transport({"gateway": {"enabled": False}}, inner), inner)
        self.assertIsInstance(wrap_gateway_transport({"gateway": {"enabled": True}}, inner), GatewayTransport)
        with self.assertRaises(ValueError):
            wrap_gateway_transport({"gateway": {"enabled": True, "token": "inline-secret"}}, inner)
        with self.assertRaises(TypeError):
            wrap_gateway_transport({"gateway": "yes"}, inner)
        with self.assertRaises(TypeError):
            wrap_gateway_transport({"gateway": {"enabled": True}}, object())  # not the default per-call transport

    def test_run_id_must_be_32_lowercase_hex(self):
        self.assertIsNone(requested_run_id({}))
        self.assertEqual(requested_run_id({"run_id": "a" * 32}), "a" * 32)
        for bad in ("A" * 32, "a" * 31, "../x" + "a" * 28, 5, ""):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    requested_run_id({"run_id": bad})


class RealRun(unittest.TestCase):
    def setUp(self):
        Recorder.seen = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def run_agent(self, **extra):
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded

        config = {
            "target": {"url": f"http://127.0.0.1:{self.server.server_address[1]}"},
            "scope": {"destructive_actions": False},
            "goal": {"description": "Look at the page."},
            "policy": {"execution_profile": "read_only_first"},
            "runtime": {"max_steps": 3, "worker_count": 1, "max_run_seconds": 60, "request_timeout_seconds": 5,
                        "artifact_dir": str(self.root / "out")},
            "planner": {"mode": "state_based"},
            "response_filter": "passthrough",  # this test is about identifiers on the wire, not about filtering
            **extra,
        }
        path = self.root / "agent.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        summary = _inspect_loaded(path, config, check_roe_file=False)
        return run_assessment(path, config, summary)

    def test_the_chosen_run_id_names_the_run_and_the_wire_carries_the_recorded_action_ids(self):
        run_id = "ab12" * 8
        with patch.dict(os.environ, {TOKEN_ENV: TOKEN}):
            result = self.run_agent(run_id=run_id, gateway={"enabled": True, "control_token_env": TOKEN_ENV})
        self.assertEqual(Path(result["run_dir"]).name, run_id)
        self.assertTrue(Recorder.seen)
        wire_ids = {item["headers"][ACTION_ID_HEADER] for item in Recorder.seen}
        self.assertTrue(all(item["headers"][CONTROL_HEADER] == TOKEN for item in Recorder.seen))
        with closing(sqlite3.connect(self.root / "out" / "runs" / run_id / "tasks.sqlite3")) as db:
            recorded = {row[0] for row in db.execute("SELECT action_id FROM traffic_captures")}
        self.assertEqual(wire_ids, recorded)  # the id the Gateway sees is the id the Agent stored with the capture
        for path in (self.root / "out" / "runs" / run_id).rglob("*"):
            if path.is_file() and path.name != "tasks.sqlite3":
                self.assertNotIn(TOKEN.encode(), path.read_bytes(), str(path))

    def test_gateway_url_rewrites_wire_origin_but_preserves_logical_path(self):
        gateway_url = f"http://127.0.0.1:{self.server.server_address[1]}"
        action = HttpAction(method="GET", url="http://logical-target.invalid/api/check?probe=1",
                            reason="r", action_id="action-rewrite")
        with patch.dict(os.environ, {TOKEN_ENV: TOKEN}):
            GatewayTransport(RequestsHttpTransport(), gateway_url=gateway_url,
                             control_token_env=TOKEN_ENV)(action)
        self.assertEqual(Recorder.seen[-1]["path"], "/api/check?probe=1")

    def test_without_the_gateway_config_no_identifying_headers_are_sent(self):
        self.run_agent()
        self.assertTrue(Recorder.seen)
        for item in Recorder.seen:
            self.assertNotIn(ACTION_ID_HEADER, item["headers"])
            self.assertNotIn(CONTROL_HEADER, item["headers"])

    def test_a_run_id_that_already_exists_is_refused(self):
        run_id = "cd34" * 8
        self.run_agent(run_id=run_id)
        with self.assertRaises(FileExistsError):
            self.run_agent(run_id=run_id)


if __name__ == "__main__":
    unittest.main()
