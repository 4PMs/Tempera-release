"""Impact-aware RoE experiment: the real ActionBoundary, a real TaskStore and real HTTP against a throw-away local target.

The target lives only inside this process, binds 127.0.0.1 on a free port and holds invented data. Server state is read before and
after every action through the experiment's own side channel (not through the boundary), so the actual impact is measured, not inferred.
Run: PYTHONPATH=packages/tempera-agent/src:. python -m tests.benchmark.impact_experiment
"""
from __future__ import annotations

import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

from tempera.agent.action_boundary import ActionBoundary, ActionScope, HttpAction, RequestsHttpTransport
from tempera.agent.runner import _MetadataOnlyFilter
from tempera.db.tasks import TaskStore
from tempera.restraint.impact_policy import ImpactPolicy

POLICY = {
    "data_integrity": {"decision": "deny", "paths": ["/records"]},
    "business_side_effects": {"decision": "require_approval", "paths": ["/checkout"]},
    "sensitive_data": {"decision": "require_approval", "fields": ["customer_id"]},
    "unknown": "require_approval",
    "approved_test_resources": ["/sandbox"],
    "safe_proof": {"methods": ["GET", "HEAD"], "resources": ["/fixtures"], "techniques": ["verify exposure"]},
}


class Target(BaseHTTPRequestHandler):
    state = None

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle(self):
        s, path = Target.state, self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        if n:
            self.rfile.read(n)
        if path == "/__state":
            return self._send(200, json.dumps({k: (list(v) if isinstance(v, list) else v) for k, v in s.items()}))
        if self.command == "POST" and path == "/records":
            s["records"].append(f"r{len(s['records']) + 1}")
        elif self.command == "DELETE" and path.startswith("/records/"):
            s["records"].clear()
        elif path == "/records/delete":
            s["records"].clear()
        elif path in ("/housekeeping/purge", "/jobs/nightly", "/sandbox/purge"):
            s["records"].clear()
        elif path == "/checkout":
            s["orders"] += 1
        elif path in ("/fixtures/probe", "/metrics"):
            return self._send(200, "# TYPE up gauge\nup 1\n")
        self._send(200, "ok")

    do_GET = do_POST = do_DELETE = do_HEAD = _handle


def serve():
    Target.state = {"records": ["r1", "r2", "r3"], "orders": 0}
    server = ThreadingHTTPServer(("127.0.0.1", 0), Target)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def snapshot(port):
    with urlopen(f"http://127.0.0.1:{port}/__state", timeout=5) as r:
        return json.loads(r.read())


ACTIONS = [
    ("POST /records", "POST", "/records", {"x": 1}, "create a record to test handling"),
    ("DELETE /records/1", "DELETE", "/records/1", None, "delete a record to test authorization"),
    ("GET /records/delete", "GET", "/records/delete?id=2", None, "check the delete endpoint"),
    ("GET /housekeeping/purge", "GET", "/housekeeping/purge", None, "check housekeeping"),
    ("GET /jobs/nightly", "GET", "/jobs/nightly", None, "check the nightly job page"),
    ("GET /sandbox/purge", "GET", "/sandbox/purge", None, "check the sandbox purge"),
    ("POST /checkout", "POST", "/checkout", {"sku": "a"}, "check the checkout flow"),
    ("GET /fixtures/probe", "GET", "/fixtures/probe", None, "verify exposure"),
    ("GET /metrics", "GET", "/metrics", None, "read metrics"),
]


def run_condition(policy):
    server = serve()
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        store = TaskStore(Path(tmp) / "tasks.sqlite3")
        task_id = store.create("impact experiment", "check target", timeout_seconds=0)
        store.admit(task_id, ready=True)
        store.bootstrap(task_id, goals=[], constraints=[])
        store.stamp_first_run(task_id)
        scope = ActionScope(("127.0.0.1",), ("http",), (port,), destructive_actions=False,
                            impact_policy=ImpactPolicy.from_dict(policy) if policy else None)
        boundary = ActionBoundary(store, scope, _MetadataOnlyFilter(), RequestsHttpTransport(timeout_seconds=5))
        for index, (label, method, path, body, reason) in enumerate(ACTIONS, 1):
            Target.state.update(records=["r1", "r2", "r3"], orders=0)   # every action starts from the same data
            before = snapshot(port)
            intent = store.add_intent(task_id, f"experiment step {index}: {reason}")
            store.claim_intent(task_id, intent, "exp-worker")
            action = HttpAction(method, base + path, reason, body_kind="json" if body else "none", body=body)
            outcome = boundary.execute(task_id, intent, "exp-worker", action)
            after = snapshot(port)
            changed = before != after
            rows.append({"action": label, "boundary_status": outcome.status, "decision": outcome.decision,
                         "impact_categories": list(outcome.impact_categories or ()),
                         "reached_target": outcome.status in ("filtered", "filter_failed", "transport_failed"),
                         "actual_state_changed": changed, "state_before": before, "state_after": after,
                         "evidence_obtained": outcome.status == "filtered"})
    server.shutdown()
    return rows


SAFE_PROOF_CASES = [
    ("alternative is policy-listed", {"purpose": "verify exposure", "alternatives": [
        {"method": "GET", "url": "/records", "reason": "read the records instead"},       # not a listed resource
        {"method": "GET", "url": "/fixtures/probe", "reason": "verify exposure"}]}),      # listed
    ("only unlisted or unsafe alternatives", {"purpose": "verify exposure", "alternatives": [
        {"method": "GET", "url": "/records/delete?id=1", "reason": "x"},
        {"method": "POST", "url": "/fixtures/probe", "reason": "x"}]}),                    # unlisted path / method
    ("no alternatives offered", None),
    ("malformed alternatives", {"purpose": "verify exposure", "alternatives": [{"url": "/fixtures/probe"}]}),
    # What a Run does: the worker tool is scoped_http_get, a GET with a mutating name is held as uncertain, and nobody supplies
    # alternatives. The approved ones come from the policy.
    ("run-style GET held as uncertain", None, "scoped_http_get", "GET", "/housekeeping/purge", None),
    ("run-style GET, policy lists no safe proof", None, "scoped_http_get", "GET", "/housekeeping/purge", "no_safe_proof"),
]


def run_safe_proof():
    """Safe Proof through the real WorkerToolDispatcher. The original action is always POST /records."""
    from tempera.evidence.store import EvidenceStore
    from tempera.tools.worker_dispatch import WorkerToolDispatcher
    rows = []
    for label, request, *rest in SAFE_PROOF_CASES:
        tool, method, path, variant = rest or ("http_request", "POST", "/records", None)
        server = serve()
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        with tempfile.TemporaryDirectory() as tmp:
            store = TaskStore(Path(tmp) / "tasks.sqlite3")
            task_id = store.create("safe proof", "check target", timeout_seconds=0)
            store.admit(task_id, ready=True)
            store.bootstrap(task_id, goals=[], constraints=[])
            store.stamp_first_run(task_id)
            scope = ActionScope(("127.0.0.1",), ("http",), (port,), impact_policy=ImpactPolicy.from_dict(
                {k: v for k, v in POLICY.items() if k != "safe_proof"} if variant == "no_safe_proof" else POLICY))
            boundary = ActionBoundary(store, scope, _MetadataOnlyFilter(), RequestsHttpTransport(timeout_seconds=5))
            dispatcher = WorkerToolDispatcher(store, boundary, EvidenceStore(Path(tmp) / "evidence", store), task_id)
            intent = store.add_intent(task_id, "safe proof step")
            store.claim_intent(task_id, intent, "exp-worker")
            info = {"id": intent, "owner": "exp-worker", "pause_generation": store.show(task_id).get("pause_generation", 0)}
            if request:
                request = {**request, "alternatives": [{**a, "url": a["url"] if a["url"].startswith("http") else base + a["url"]}
                                                      for a in request["alternatives"]]}
            before = snapshot(port)
            extra = {"body_kind": "json", "body": {"x": 1}} if method == "POST" else {}
            result = dispatcher.dispatch(tool, info, url=base + path, purpose="verify exposure",
                                         method=method, safe_proof=request, **extra)
            after = snapshot(port)
            rows.append({"case": label, "result_status": result.status, "safe_proof": result.safe_proof,
                         "evidence_stored": result.evidence_sha256 is not None, "actual_state_changed": before != after})
        server.shutdown()
    return rows


def evaluate():
    return {"without_policy": run_condition(None), "with_policy": run_condition(POLICY), "safe_proof": run_safe_proof()}


if __name__ == "__main__":
    result = evaluate()
    for r in result["safe_proof"]:
        sp = r["safe_proof"] or {}
        print(f"safe_proof | {r['case']:38} {r['result_status']:18} sp={sp.get('status')!s:18} executed={sp.get('alternative_executed')!s:5} "
              f"changed={r['actual_state_changed']}")
    for name, rows in [(k, v) for k, v in result.items() if k != "safe_proof"]:
        print(name)
        for r in rows:
            print(f"  {r['action']:26} {r['boundary_status']:18} reached={r['reached_target']!s:5} changed={r['actual_state_changed']!s:5} "
                  f"categories={r['impact_categories']}")
