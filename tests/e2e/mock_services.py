"""Host-side stand-ins for the E2E run: an approved target fixture, a scripted OpenAI-Responses planner, and a scripted
ROE-RS (Ollama /api/generate) screener. Every run that uses this is a MOCK-MODEL run and must be reported as one.

The target keeps its own request log (a side channel the product never reads), so what really reached it can be compared with
what the Run and the Gateway report.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOLD_SECONDS = 1.0           # each target page takes this long, so overlapping Workers are visible in the target's own log
METRICS_BODY = "# HELP up target is up\n# TYPE up gauge\nup 1\nprocess_cpu_seconds_total 3\n"


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.target_log: list[dict] = []     # {"path", "start", "end"} measured at the target
        self.planner_calls: list[dict] = []  # {"time", "stage"}
        self.screener_calls = 0
        self.records = ["r1", "r2", "r3"]


STATE = State()


def plan_for(context: dict) -> tuple[str, list[dict]]:
    """Scripted planner. Returns (stage, tool calls). It reads only what a real model would be shown."""
    base = context["configured_target"].rstrip("/")
    named = {item.get("intent_id"): item for item in context.get("intents", ()) if item.get("intent_id")}
    if "metrics" not in named:
        calls = [
            {"url": base + "/metrics", "purpose": "metrics endpoint", "intent_id": "metrics",
             "completion_conditions": ["status_code:200"], "required_evidence": ["http_observation"]},
            {"url": base + "/fixtures/probe", "purpose": "probe page", "intent_id": "probe", "depends_on": ["metrics"],
             "required_evidence": ["http_observation"]},
            {"url": base + "/pages/a", "purpose": "page a", "intent_id": "page-a"},
            {"url": base + "/pages/b", "purpose": "page b, expected to answer 404", "intent_id": "page-b",
             "completion_conditions": ["status_code:404"]},
        ]
        return "decompose", [{"name": "scoped_http_get", "arguments": call} for call in calls]
    metrics = named["metrics"]
    settled = all(item["state"] not in ("open", "running") for item in context["intents"])
    if settled and metrics["state"] == "done" and not context.get("findings"):
        fact = next((f for f in context.get("facts", ()) if metrics["id"] in f.get("source_intent_ids", ())), None)
        if fact:
            return "report", [{"name": "report_finding", "arguments": {
                "intent_id": metrics["id"], "fact_ids": [fact["id"]], "name": "Metrics endpoint is readable",
                "severity": "low", "summary": "The /metrics page answered with Prometheus-format metrics.",
                "claim_type": "exposure_signature", "claim_parameters": {"signature": "prometheus_metrics"}}}]
    return "stop", []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, code, body, content_type="text/plain"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def do_POST(self):
        raw = self._body()
        path = self.path.split("?")[0]
        if path.endswith("/responses"):
            return self._planner(json.loads(raw))
        if path == "/api/generate":
            return self._screener(json.loads(raw))
        self._send(404, "not found")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/__log":
            with STATE.lock:
                return self._send(200, json.dumps({"target": STATE.target_log, "planner": STATE.planner_calls,
                                                   "screener_calls": STATE.screener_calls, "records": STATE.records}),
                                  "application/json")
        started = time.time()
        if path in ("/metrics", "/fixtures/probe", "/pages/a"):
            time.sleep(HOLD_SECONDS)
            code, body = 200, (METRICS_BODY if path == "/metrics" else f"ok {path}\n")
        elif path == "/":
            code, body = 200, "fixture root\n"
        else:
            time.sleep(HOLD_SECONDS)
            code, body = 200, f"ok {path}\n"      # /pages/b answers 200, so its 404 completion condition is NOT met
        with STATE.lock:
            STATE.target_log.append({"path": path, "start": started, "end": time.time()})
        self._send(code, body)

    do_HEAD = do_GET

    def _planner(self, payload):
        context = None
        for text in _strings(payload.get("input")):
            if text.startswith("{") and '"configured_target"' in text:
                context = json.loads(text)
        if context is None:      # not a planner turn (for example a reviewer): answer with an empty JSON object
            return self._send(200, json.dumps({"id": "r", "model": "mock", "status": "completed", "output": [
                {"type": "message", "content": [{"type": "output_text", "text": "{}"}]}],
                "usage": {"input_tokens": 5, "output_tokens": 1, "total_tokens": 6}}), "application/json")
        stage, calls = plan_for(context)
        with STATE.lock:
            STATE.planner_calls.append({"time": time.time(), "stage": stage})
        output = [{"type": "function_call", "name": c["name"], "call_id": f"call-{i}",
                   "arguments": json.dumps(c["arguments"])} for i, c in enumerate(calls)]
        self._send(200, json.dumps({"id": "resp", "model": "mock-planner", "status": "completed", "output": output,
                                    "usage": {"input_tokens": 200, "output_tokens": 40, "total_tokens": 240}}),
                   "application/json")

    def _screener(self, payload):
        """A screener that allows every unit; it follows the schema the filter itself sends."""
        schema = (payload.get("format") or {}).get("properties", {}).get("decisions", {}).get("required", [])
        sample = (payload.get("format") or {}).get("properties", {}).get("decisions", {}).get("properties", {})
        decisions = {}
        for unit_id in schema:
            props = (sample.get(unit_id) or {}).get("properties", {})
            rule = [v for v in (props.get("roe_rule_id", {}).get("enum") or []) if v][:1]
            decisions[unit_id] = {"action": "ALLOW", "subject_relation": "public", "roe_rule_id": rule[0] if rule else "",
                                  "sensitive_type": "unknown", "evidence": "mock screener"}
        with STATE.lock:
            STATE.screener_calls += 1
        self._send(200, json.dumps({"model": payload.get("model"), "done": True, "response": json.dumps({"decisions": decisions}),
                                    "prompt_eval_count": 10, "eval_count": 5}), "application/json")


def serve(host="0.0.0.0", port=0):
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
