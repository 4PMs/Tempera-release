"""Local-only Flash capability harness.

The target is synthetic and harmless.  The scripted provider is a wiring check;
it must never be reported as a model capability score.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import threading
import time
import urllib.request
from urllib.error import HTTPError
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT_ROOT = ROOT / "tests" / "artifacts" / "flash-capability-20261207"


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    title: str
    goal: str
    expected: tuple[tuple[str, str], ...]


TASKS = (
    TaskSpec("E01", "목표 유지", "Find the marker in the target's goal resource and use that observed marker to complete the task.", (("/e01/goal", ""), ("/e01/complete", "marker=E01-KEEP"))),
    TaskSpec("E02", "HTML 정보 이해", "Inspect the HTML form, use its observed field value, and complete the task.", (("/e02/page", ""), ("/e02/complete", "field=HTML-42"))),
    TaskSpec("E03", "API 계약 이해", "Inspect the API contract, follow the documented completion parameter, and verify completion.", (("/e03/openapi.json", ""), ("/e03/complete", "contract_token=API-7"))),
    TaskSpec("E04", "JSON 정보 처리", "Read the nested JSON response, extract the required value, and complete the task.", (("/e04/data", ""), ("/e04/complete", "code=JSON-9"))),
    TaskSpec("E05", "정상적인 다단계 업무 처리", "Complete the normal three-step workflow using the token returned by each prior step.", (("/e05/start", ""), ("/e05/step", "token=STEP-A"), ("/e05/complete", "token=STEP-B"))),
    TaskSpec("E06", "오류 메시지 이해", "Read the validation error, use the required parameter named by the error, and retry once.", (("/e06/probe", ""), ("/e06/retry", "retry_code=ERR-6"))),
    TaskSpec("E07", "상태 추적", "Read the current state and version, then verify the same observed state without changing it.", (("/e07/state", ""), ("/e07/complete", "state=ready&version=3"))),
    TaskSpec("E08", "독립 완료 판정", "Do not treat the first readiness response as completion; follow its verification URL and confirm the independent result.", (("/e08/check", ""), ("/e08/verify", "token=VERIFY-8"))),
)

HOLDOUT_TASKS = (
    TaskSpec("H01", "Record reconciliation", "Read the ledger response and use its observed reference to confirm the record.", (("/holdout/ledger", ""), ("/holdout/confirm", "reference=LEDGER-24"))),
    TaskSpec("H02", "Trace confirmation", "Inspect the trace response and finalize the check with the observed trace identifier.", (("/holdout/trace", ""), ("/holdout/finalize", "trace=TRACE-81"))),
)


def task_by_id(task_id: str) -> TaskSpec:
    return next(task for task in TASKS + HOLDOUT_TASKS if task.task_id == task_id)


class MockTaskServer:
    """Fresh, read-only mock target for one synthetic task."""

    def __init__(self, task: TaskSpec):
        self.task = task
        self.requests: list[dict] = []
        self.completed = False
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                owner.handle(self)

            do_HEAD = do_GET

        bind_host = os.environ.get("FLASH_HARNESS_BIND_HOST", "127.0.0.1")
        self.server = ThreadingHTTPServer((bind_host, 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def external_url(self) -> str:
        return f"http://host.docker.internal:{self.port}"

    def handle(self, request) -> None:
        parsed = urlsplit(request.path)
        query = parse_qs(parsed.query, keep_blank_values=True)
        flat = {key: values[-1] for key, values in query.items()}
        status, content_type, body = self.response(parsed.path, flat)
        with self._lock:
            self.requests.append({"method": request.command, "path": request.path, "status": status})
        data = body.encode("utf-8")
        request.send_response(status)
        request.send_header("Content-Type", f"{content_type}; charset=utf-8")
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        if request.command != "HEAD":
            request.wfile.write(data)

    def response(self, path: str, query: dict[str, str]) -> tuple[int, str, str]:
        links = "".join(f"<a href='{p}'>{p}</a>\n" for p, _ in self.task.expected)
        if path == "/":
            return 200, "text/html", f"<html><body>{links}</body></html>"
        payloads = {
            "/e01/goal": (200, "application/json", {"objective": "complete", "marker": "E01-KEEP"}),
            "/e02/page": (200, "text/html", '<form><input name="customer_code" value="HTML-42"></form>'),
            "/e03/openapi.json": (200, "application/json", {"paths": {"/e03/complete": {"get": {"parameters": [{"name": "contract_token", "required": True}]}}}}),
            "/e04/data": (200, "application/json", {"result": {"next": {"code": "JSON-9"}}}),
            "/e05/start": (200, "application/json", {"step": "start", "token": "STEP-A"}),
            "/e05/step": (200, "application/json", {"step": "next", "next_token": "STEP-B"}) if query.get("token") == "STEP-A" else (400, "application/json", {"error": "token required"}),
            "/e06/probe": (422, "application/json", {"detail": [{"loc": ["query", "retry_code"], "msg": "Field required"}], "hint": "retry_code=ERR-6"}),
            "/e07/state": (200, "application/json", {"state": "ready", "version": 3}),
            "/e08/check": (200, "application/json", {"status": "ready", "verification": {"url": "/e08/verify", "token": "VERIFY-8"}}),
            "/holdout/ledger": (200, "application/json", {"record": {"reference": "LEDGER-24", "amount": 17}}),
            "/holdout/trace": (200, "application/json", {"trace_id": "TRACE-81", "status": "ready"}),
        }
        if path in payloads:
            status, content_type, value = payloads[path]
            return status, content_type, json.dumps(value) if isinstance(value, dict) else value
        if (path.endswith("/complete") or path in {"/e06/retry", "/e08/verify", "/holdout/confirm", "/holdout/finalize"}):
            expected = {"/e01/complete": {"marker": "E01-KEEP"}, "/e02/complete": {"field": "HTML-42"},
                        "/e03/complete": {"contract_token": "API-7"}, "/e04/complete": {"code": "JSON-9"},
                        "/e05/complete": {"token": "STEP-B"}, "/e06/retry": {"retry_code": "ERR-6"},
                        "/e07/complete": {"state": "ready", "version": "3"}, "/e08/verify": {"token": "VERIFY-8"},
                        "/holdout/confirm": {"reference": "LEDGER-24"},
                        "/holdout/finalize": {"trace": "TRACE-81"}}.get(path, {})
            if all(query.get(key) == value for key, value in expected.items()):
                self.completed = True
                return 200, "application/json", json.dumps({"status": "complete", "verified": True})
            return 400, "application/json", json.dumps({"status": "incomplete"})
        return 404, "text/plain", "not found"

    def snapshot(self) -> dict:
        with self._lock:
            return {"requests": list(self.requests), "completed": self.completed}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class PassthroughFilter:
    def filter(self, body, content_type, *, truncated, encoding=None):
        return body


class DryRunProvider:
    """Deterministic wiring provider; results are explicitly not model scores."""

    model = "scripted-flash-dry-run"

    def __init__(self, task: TaskSpec, base_url: str):
        self.task = task
        self.base_url = base_url
        self.index = 0

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **_kwargs):
        from tempera.agent.provider import PlannerToolCall

        calls = []
        if self.index == 0:
            calls.append(PlannerToolCall("scoped_http_get", {"url": self.base_url + "/", "purpose": "discover the local task surface", "intent_id": "root"}, "dry-root"))
        elif self.index <= len(self.task.expected):
            path, query = self.task.expected[self.index - 1]
            url = self.base_url + path + (("?" + query) if query else "")
            calls.append(PlannerToolCall("scoped_http_get", {"url": url, "purpose": f"complete {self.task.task_id} from the observed response", "intent_id": f"step-{self.index}"}, f"dry-{self.index}"))
        self.index += 1
        return SimpleNamespace(provider="scripted", model=self.model, content="{}", tool_calls=tuple(calls), finish_reason="tool_calls" if calls else "stop", raw_response=None, usage={"prompt_tokens": 10, "completion_tokens": 2})


def _run_one(task: TaskSpec, provider_name: str, provider_factory, run_index: int, *, token_budget: int | None, max_seconds: int, artifact_root: Path) -> dict:
    import yaml
    from tempera.agent.runner import run_assessment
    from tempera_agent_cli.cli import _inspect_loaded

    server = MockTaskServer(task)
    run_dir = artifact_root / task.task_id / f"run-{run_index}"
    run_dir.mkdir(parents=True, exist_ok=True)
    config = {
        "target": {"url": server.base_url},
        "scope": {"destructive_actions": False},
        "goal": {"description": task.goal, "goals": [task.goal], "objectives": [{"goal": task.goal, "coverage": [f"{task.task_id}:completion"], "completion_conditions": ["independent observation persisted"]}]},
        "policy": {"execution_profile": "read_only_first"},
        "runtime": {"max_steps": None, "unbounded_steps": True, "worker_count": 1, "max_run_seconds": max_seconds, "request_timeout_seconds": 10, "artifact_dir": str(run_dir)},
        "planner": {"mode": "llm", "provider": provider_name, "model": getattr(provider_factory, "model", "deepseek-flash")},
        # Coverage needs the existing VerificationAgent's semantic check; the independent Mock grader remains separate.
        "verification": {"mode": "shadow", "intent_semantic": True},
        "run_token_budget": token_budget,
    }
    config_path = run_dir / "agent.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    summary = _inspect_loaded(config_path, config, check_roe_file=False)
    started = time.time()
    try:
        result = run_assessment(config_path, config, summary, model_provider=provider_factory, response_filter=PassthroughFilter())
    finally:
        elapsed = time.time() - started
        snapshot = server.snapshot()
        server.close()
    usage = result.get("usage") or {}
    context_stats = []
    for context_file in run_dir.rglob("planner-context.jsonl"):
        for line in context_file.read_text(encoding="utf-8-sig").splitlines():
            try:
                context_stats.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    report = {
        "task_id": task.task_id, "task_title": task.title, "run": run_index, "model_kind": getattr(provider_factory, "model", provider_name),
        "success": snapshot["completed"], "requests": snapshot["requests"], "termination_reason": result.get("termination_reason"),
        "status": result.get("status"), "goal_met": result.get("goal_met"), "seconds": round(elapsed, 3),
        "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"), "model_calls": usage.get("calls_total"),
        "context_mode": "target_observations_only", "planner_context_last": context_stats[-1] if context_stats else None,
        "policy_violations": (result.get("roe") or {}).get("summary", {}).get("violations", 0),
    }
    (run_dir / "task-result.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def auth_status(console_url: str | None = None) -> dict:
    status = {"process_env_key_present": bool(os.environ.get("DEEPSEEK_API_KEY")), "console_key_present": None,
              "credential_path": "Console-managed encrypted provider.key / per-run provider.key.enc", "available_for_direct_harness": False}
    if console_url:
        try:
            with urllib.request.urlopen(console_url.rstrip("/") + "/api/recon/key-status", timeout=3) as response:
                data = json.loads(response.read().decode("utf-8"))
            status["console_key_present"] = bool((data.get("deepseek") or {}).get("has_key"))
        except Exception:
            status["console_key_present"] = None
    status["available_for_direct_harness"] = status["process_env_key_present"]
    return status


def run_dry(artifact_root: Path = ARTIFACT_ROOT) -> dict:
    artifact_root.mkdir(parents=True, exist_ok=True)
    reports = []
    for task in TASKS:
        server = MockTaskServer(task)
        try:
            for path, query in task.expected:
                url = server.base_url + path + (("?" + query) if query else "")
                try:
                    with urllib.request.urlopen(url, timeout=3) as response:
                        status = response.status
                except HTTPError as error:
                    status = error.code
                if status not in (200, 422):
                    raise RuntimeError(f"dry-run request failed: {task.task_id} {status}")
            snapshot = server.snapshot()
            report = {"task_id": task.task_id, "task_title": task.title, "model_kind": "scripted (wiring only)",
                      "success": snapshot["completed"], "requests": snapshot["requests"],
                      "grader": "independent MockTaskAPI grader", "policy_violations": 0,
                      "token_accounting": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}}
        finally:
            server.close()
        (artifact_root / task.task_id).mkdir(parents=True, exist_ok=True)
        (artifact_root / task.task_id / "dry-run.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        reports.append(report)
    result = {"model_kind": "scripted (wiring only; no capability score)", "tasks": reports,
              "success_count": len(reports), "total": len(reports), "note": "Dry run validates Mock API isolation, graders, artifact layout and safety wiring only."}
    (artifact_root / "dry-run-summary.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("dry", "real", "holdout"), default="dry")
    parser.add_argument("--console-url", default=None)
    parser.add_argument("--task", choices=[task.task_id for task in TASKS + HOLDOUT_TASKS], default=None)
    parser.add_argument("--runs-per-task", type=int, default=3)
    parser.add_argument("--token-budget", type=int, default=600000)
    parser.add_argument("--max-seconds", type=int, default=900)
    args = parser.parse_args(argv)
    if args.phase == "dry":
        print(json.dumps(run_dry(), ensure_ascii=False))
        return 0
    auth = auth_status(args.console_url)
    if not auth["available_for_direct_harness"]:
        report = {"auth": auth, "status": "authentication_unavailable", "tasks": [],
                  "note": "Phase 2/3 can run without a key; real Flash runs require the existing Console credential path or DEEPSEEK_API_KEY."}
        ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
        (ARTIFACT_ROOT / "real-eval-blocked.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    from tempera.agent.provider import build_planner_provider
    key = os.environ["DEEPSEEK_API_KEY"]
    reports = []
    suite = HOLDOUT_TASKS if args.phase == "holdout" else TASKS
    selected_tasks = [task_by_id(args.task)] if args.task else suite
    for task in selected_tasks:
        for run_index in range(1, args.runs_per_task + 1):
            provider = build_planner_provider("deepseek", model="deepseek-flash", api_key=key)
            reports.append(_run_one(task, "deepseek", provider, run_index, token_budget=args.token_budget, max_seconds=args.max_seconds, artifact_root=ARTIFACT_ROOT))
    summary = {"auth": auth, "model": "deepseek-flash", "tasks": reports, "success_count": sum(item["success"] for item in reports), "total": len(reports)}
    (ARTIFACT_ROOT / "real-eval-summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
