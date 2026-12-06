"""Local, non-benchmark integration checks for the governed HTTP capability."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

from tempera.agent.action_boundary import ActionScope, HttpAction, RawResponse, RequestsHttpTransport
from tempera.agent.action_boundary import ActionOutcome
from tempera.agents.pentest.agent import PentestAgent
from tempera.agents.strategy.planner import AssessmentPlanner, http_request_intent, parse_http_request_intent
from tempera.tools.worker_dispatch import WorkerToolDispatcher


class _MethodServer(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *_args):
        pass

    def _reply(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else b""
        type(self).seen.append((self.command, body))
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b"ok")

    do_GET = _reply
    do_HEAD = _reply
    do_OPTIONS = _reply
    do_POST = _reply
    do_PUT = _reply
    do_PATCH = _reply
    do_DELETE = _reply


def test_requests_transport_handles_all_standard_methods_against_local_server():
    _MethodServer.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MethodServer)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/fixture"
        transport = RequestsHttpTransport(timeout_seconds=3)
        bodies = {"POST": {"x": "post"}, "PUT": {"x": "put"}, "PATCH": {"x": "patch"}}
        for method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"):
            body = bodies.get(method)
            response = transport(HttpAction(
                method, base, "local approved fixture", may_modify_state=method not in {"GET", "HEAD", "OPTIONS"},
                body_kind="json" if body is not None else "none", body=body,
            ))
            assert isinstance(response, RawResponse)
            assert response.status_code == 200
        assert [method for method, _body in _MethodServer.seen] == [
            "GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"
        ]
        assert _MethodServer.seen[-4][1] == b'{"x":"post"}'
    finally:
        server.shutdown()
        server.server_close()


def test_pentest_agent_selects_general_http_request_for_all_methods():
    selected = []

    class Dispatcher:
        def dispatch(self, tool, intent, **kwargs):
            selected.append((tool, kwargs["method"], kwargs["body_kind"]))
            return SimpleNamespace(tool=tool, status="filtered", outcome="success")

    agent = PentestAgent(
        task_id=1, dispatcher=Dispatcher(), constraint_reviewer=SimpleNamespace(allows=lambda *a, **k: True),
        scope=SimpleNamespace(), task_assets=[], record_observation=lambda *a, **k: SimpleNamespace(
            fact_text=lambda **fields: "fact"), prior_observations=lambda: [], capability_only=False,
    )
    for method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"):
        body = {"x": method.lower()} if method in {"POST", "PUT", "PATCH"} else None
        text = http_request_intent(
            "http://127.0.0.1:18080/fixture", "local fixture", method,
            body_kind="json" if body is not None else "none", body=body,
        )
        assert parse_http_request_intent(text)[0] == method
        result = agent.execute({"task_id": 1}, {"id": len(selected) + 1, "text": text})
        assert result.facts == ("fact",)
    assert selected == [
        ("scoped_http_get", "GET", "none"), ("scoped_http_get", "HEAD", "none"),
        ("http_request", "OPTIONS", "none"), ("http_request", "POST", "json"),
        ("http_request", "PUT", "json"), ("http_request", "PATCH", "json"),
        ("http_request", "DELETE", "none"),
    ]


def test_generic_read_only_http_intents_use_the_legacy_read_path():
    selected = []

    class Dispatcher:
        def dispatch(self, tool, intent, **kwargs):
            selected.append((tool, kwargs["method"], kwargs["query"], kwargs["headers"]))
            return SimpleNamespace(tool=tool, status="filtered", outcome="success")

    agent = PentestAgent(
        task_id=1, dispatcher=Dispatcher(), constraint_reviewer=SimpleNamespace(allows=lambda *a, **k: True),
        scope=SimpleNamespace(), task_assets=[], record_observation=lambda *a, **k: SimpleNamespace(
            fact_text=lambda **fields: "fact"), prior_observations=lambda: [], capability_only=False,
    )
    for method in ("GET", "HEAD"):
        text = http_request_intent(
            "http://127.0.0.1:18080/fixture", "legacy read compatibility", method,
            query={"probe": "1"}, headers={"Accept": "text/plain"},
        )
        assert json.loads(text)["kind"] == "http_request"
        result = agent.execute({"task_id": 1}, {"id": len(selected) + 1, "text": text})
        assert result.facts == ("fact",)
    assert selected == [
        ("scoped_http_get", "GET", {"probe": "1"}, {"Accept": "text/plain"}),
        ("scoped_http_get", "HEAD", {"probe": "1"}, {"Accept": "text/plain"}),
    ]


def test_strategy_planner_accepts_all_standard_methods_on_the_general_tool():
    planner = AssessmentPlanner(
        "http://127.0.0.1:18080/fixture",
        ActionScope(("127.0.0.1",), ("http",), (18080,)), evidence=None, model=None,
    )
    for method in ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"):
        body = {"x": method.lower()} if method in {"POST", "PUT", "PATCH"} else None
        call = SimpleNamespace(
            name="http_request",
            arguments=json.dumps({
                "url": "http://127.0.0.1:18080/fixture", "purpose": "local fixture", "method": method,
                "body_kind": "json" if body is not None else "none", "body": body,
            }),
            id=method,
        )
        result = planner._action_tool_call_plan([call], {"intents": []})
        assert len(result.intents) == 1
        assert parse_http_request_intent(result.intents[0].summary)[0] == method


def test_dispatcher_derives_state_change_from_method_not_model_flag():
    captured = []

    class Boundary:
        scope = SimpleNamespace(impact_policy=None)

        def execute(self, *args, **kwargs):
            captured.append(args[3])
            return ActionOutcome("filtered", "allow", status_code=200, body=b"ok")

    evidence = SimpleNamespace(put_response=lambda _outcome: "digest", read=lambda _digest: b"")
    store = SimpleNamespace(worker_still_active=lambda *args, **kwargs: True)
    dispatcher = WorkerToolDispatcher(store, Boundary(), evidence, task_id=1)
    result = dispatcher.dispatch(
        "http_request", {"id": 1, "owner": "worker", "pause_generation": 0},
        url="http://127.0.0.1:18080/fixture", purpose="approved fixture", method="PUT",
        body_kind="json", body={"x": 1}, may_modify_state=False,
    )
    assert result.status == "filtered"
    assert captured and captured[0].method == "PUT"
    assert captured[0].may_modify_state is True
