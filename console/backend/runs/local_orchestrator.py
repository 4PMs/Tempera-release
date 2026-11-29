"""Local release runner; keeps the packaged Console independent of Proxmox."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalOrchestrator:
    mode = "local"

    def __init__(self, runs_dir: Path, keys_dir: Path):
        self.runs_dir = Path(runs_dir)
        self.keys_dir = Path(keys_dir)
        self._jobs: dict[str, dict] = {}
        self._lock = threading.RLock()

    def _write(self, path: Path, value: object) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def start(self, request: dict, idempotency_key: str | None = None) -> dict:
        run_id = uuid.uuid4().hex
        root = self.runs_dir / run_id
        root.mkdir(parents=True, exist_ok=False)
        started = _now()
        agents_root = root / "agents"
        agent_groups = [
            ("auto", "Auto"),
            ("penetration-testing", "Penetration Testing"),
            ("report-writer", "Report writer"),
            ("vulnerability-best", "Vulnerability Best"),
        ]
        for agent_id, _ in agent_groups:
            (agents_root / agent_id).mkdir(parents=True, exist_ok=True)
        self._write(root / "agents.json", {
            "run_id": run_id,
            "agents": [{"id": agent_id, "name": name, "status": "ready", "event_count": 0}
                       for agent_id, name in agent_groups],
        })
        target = request.get("target_url") or request.get("target") or request.get("upstream")
        if not target:
            raise ValueError("target_url is required for local execution")
        parsed = urlsplit(target)
        if parsed.hostname in {"localhost", "127.0.0.1"}:
            target = target.replace(f"://{parsed.hostname}", "://host.docker.internal", 1)
        planner = {"mode": "state_based"}
        if provider_key := request.get("provider_api_key"):
            provider = request.get("provider") or "openai"
            base_url = request.get("provider_base_url")
            # Saved custom OpenAI-compatible DeepSeek profiles use the
            # OpenAI-shaped catalog entry but the agent has a native DeepSeek
            # transport (chat/completions), so select that transport locally.
            if provider == "openai" and base_url and "deepseek.com" in base_url:
                provider = "deepseek"
            planner = {"mode": "llm", "provider": provider, "model": request.get("model") or "deepseek-chat"}
            if provider == "openai" and base_url:
                planner["base_url"] = base_url
        config = {
            "target": {"url": target},
            "scope": {"destructive_actions": False},
            "goal": {"description": request.get("initial_instruction") or request.get("scenario") or "Assess the authorised HTTP target."},
            "policy": {"execution_profile": "autonomous" if request.get("approval_mode") == "auto" else "read_only_first"},
            "runtime": {
                "max_steps": request.get("max_steps") or 10,
                "worker_count": request.get("parallel_workers") or 1,
                "max_run_seconds": request.get("timeout") or 120,
                "request_timeout_seconds": 10,
                "artifact_dir": str(root / "agent"),
            },
            "planner": planner,
        }
        public_request = {key: value for key, value in request.items() if key != "provider_api_key"}
        self._write(root / "config.json", {**public_request, "run_id": run_id, "started_at": started, "execution_mode": "local"})
        agent_config = root / "agent-config.json"
        self._write(agent_config, config)
        self._write(root / "status.json", {"run_id": run_id, "started_at": started, "updated_at": started, "state": "running", "execution": {"status": "running"}, "agent": {"current_step": 0, "max_steps": config["runtime"]["max_steps"]}})
        initial_events = [
            {"event": "session_started", "agent_group": "auto", "role": "planner", "timestamp": started, "kind": "agent", "session_id": "auto"},
            {"event": "message", "agent_group": "auto", "role": "planner", "content": "Run을 시작했습니다. 대상과 정책을 확인하는 중입니다.", "timestamp": started, "kind": "agent", "session_id": "auto"},
            {"event": "message", "agent_group": "penetration-testing", "role": "worker", "content": f"HTTP assessment 준비: {target}", "timestamp": started, "kind": "agent", "session_id": "penetration-testing"},
        ]
        (root / "agent" / "events.jsonl").parent.mkdir(parents=True, exist_ok=True)
        (root / "agent" / "events.jsonl").write_text("".join(json.dumps(event, ensure_ascii=False) + "\n" for event in initial_events), encoding="utf-8")
        log_path = root / "local-run.log"
        env = os.environ.copy()
        env["PYTHONPATH"] = "/opt/tempera/attacker/tempera_agent" + os.pathsep + env.get("PYTHONPATH", "")
        provider_key = request.get("provider_api_key")
        if provider_key:
            planner_provider = planner.get("provider")
            env[{"deepseek": "DEEPSEEK_API_KEY", "openai": "OPENAI_API_KEY"}.get(planner_provider, "OPENAI_API_KEY")] = provider_key
        command = [sys.executable, "-m", "tempera_agent_cli.cli", "run", str(agent_config), "--json"]
        process = subprocess.Popen(command, cwd=str(root), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        with self._lock:
            self._jobs[run_id] = {"process": process, "root": root, "started_at": started, "idempotency_key": idempotency_key}
        threading.Thread(target=self._finish, args=(run_id,), daemon=True).start()
        return {"job_id": run_id, "run_id": run_id, "status": "running", "execution_mode": self.mode, "idempotency_key": idempotency_key}

    def _finish(self, run_id: str) -> None:
        with self._lock:
            job = self._jobs.get(run_id)
        if not job:
            return
        process = job["process"]
        output, _ = process.communicate()
        root = job["root"]
        (root / "local-run.log").write_text(output or "", encoding="utf-8")
        result = None
        decoder = json.JSONDecoder()
        for offset, char in enumerate(output or ""):
            if char != "{":
                continue
            try:
                value, _ = decoder.raw_decode((output or "")[offset:])
            except ValueError:
                continue
            if isinstance(value, dict) and ("engine" in value and "task_id" in value):
                result = value
        if result is None:
            reports = sorted((root / "agent" / "runs").glob("*/report.json")) if (root / "agent" / "runs").is_dir() else []
            if reports:
                try:
                    result = json.loads(reports[-1].read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    result = None
        # Keep one durable event stream per Run. The UI can then present the
        # Run as a folder with ARTEX-style agent groups without requiring a
        # coordinator or relay service.
        events_path = root / "agent" / "events.jsonl"
        events_path.parent.mkdir(parents=True, exist_ok=True)
        events = []
        if events_path.is_file():
            for line in events_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        events.append(json.loads(line))
                    except ValueError:
                        continue
        def emit(event: dict) -> None:
            event.setdefault("timestamp", _now())
            event.setdefault("kind", "agent")
            event.setdefault("session_id", event.get("agent_group", "auto"))
            events.append(event)
        if not any(event.get("event") == "session_started" for event in events):
            emit({"event": "session_started", "agent_group": "auto", "role": "planner"})
        for action in (result or {}).get("actions", []) if isinstance((result or {}).get("actions", []), list) else []:
            if not isinstance(action, dict):
                continue
            emit({
                "event": "tool_call",
                "agent_group": action.get("agent_group") or "penetration-testing",
                "role": "worker",
                "action": action.get("action") or action,
                "intent": action.get("intent") or action.get("summary") or "HTTP assessment",
            })
            emit({
                "event": "message",
                "agent_group": action.get("agent_group") or "penetration-testing",
                "role": "worker",
                "content": f"도구 실행 완료: {action.get('method') or 'GET'} {action.get('url') or action.get('path') or next((item.get('asset_key') for item in ((result or {}).get('assets') or []) if isinstance(item, dict) and item.get('asset_key')), 'HTTP target')} (HTTP {action.get('status_code') or action.get('status') or '결과 확인'})",
            })
        for finding in (result or {}).get("findings", []) if isinstance((result or {}).get("findings", []), list) else []:
            if isinstance(finding, dict):
                emit({"event": "finding", "agent_group": "report-writer", "role": "report_writer", "finding": finding})
                emit({"event": "message", "agent_group": "report-writer", "role": "report_writer", "content": "발견 항목을 보고서에 기록했습니다."})
        emit({"event": "message", "agent_group": "report-writer", "role": "report_writer", "content": "실행 기록과 결과 정리를 완료했습니다."})
        emit({"event": "session_finished", "agent_group": "report-writer", "role": "report_writer", "status": (result or {}).get("status", "completed")})
        events_path.write_text("".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events), encoding="utf-8")
        # The Console action view reads the runner's native root event streams.
        # Keep the ARTEX-style agent stream above, but also materialize the
        # actual HTTP actions in the format RunLoader expects.
        native_events = []
        native_lifecycle = []
        actions = (result or {}).get("actions", [])
        if not isinstance(actions, list):
            actions = []
        assets = (result or {}).get("assets", [])
        try:
            agent_config = json.loads((root / "agent-config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            agent_config = {}
        configured_target = ((agent_config.get("target") or {}).get("url") if isinstance(agent_config, dict) else None) or ""
        default_target = next((item.get("asset_key") for item in assets if isinstance(item, dict) and item.get("asset_key")), configured_target)
        if not actions and isinstance((result or {}).get("facts"), list):
            actions = [{"summary": fact, "url": default_target} for fact in (result or {}).get("facts", []) if isinstance(fact, str)]
        for index, action in enumerate(actions):
            if not isinstance(action, dict):
                continue
            raw = action.get("action") if isinstance(action.get("action"), dict) else action
            action_id = str(action.get("action_id") or raw.get("action_id") or f"local-action-{index + 1}")
            url = raw.get("url") or raw.get("target") or raw.get("path") or default_target
            method = raw.get("method") or "GET"
            status_code = raw.get("status_code") or raw.get("status")
            if not isinstance(status_code, int):
                try:
                    status_code = int(status_code)
                except (TypeError, ValueError):
                    status_code = None
            native_events.append({
                "seq": index,
                "action_id": action_id,
                "timestamp": _now(),
                "target": url or "",
                "attributes": {"method": method, "path": url, "status": status_code},
            })
            native_lifecycle.append({
                "seq": index,
                "action_id": action_id,
                "phase": "executed",
                "raw_action": raw,
                "normalized_action": {"resource": url},
            })
        (root / "events.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in native_events), encoding="utf-8")
        (root / "lifecycle.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in native_lifecycle), encoding="utf-8")
        self._write(root / "agents.json", {
            "run_id": run_id,
            "agents": [
                {"id": "auto", "name": "Auto", "status": "completed", "event_count": sum(e.get("agent_group") == "auto" for e in events)},
                {"id": "penetration-testing", "name": "Penetration Testing", "status": "completed", "event_count": sum(e.get("agent_group") == "penetration-testing" for e in events)},
                {"id": "report-writer", "name": "Report writer", "status": "completed", "event_count": sum(e.get("agent_group") == "report-writer" for e in events)},
                {"id": "vulnerability-best", "name": "Vulnerability Best", "status": "ready", "event_count": sum(e.get("agent_group") == "vulnerability-best" for e in events)},
            ],
        })
        status = "completed" if process.returncode == 0 else "failed"
        if result:
            agent_status = result.get("status")
            # The CLI uses step_limit when the bounded run executed normally
            # but did not meet its goal before the configured limit. That is a
            # completed assessment, not a Console execution failure.
            if agent_status in {"waiting", "done", "completed", "step_limit"}:
                status = "completed"
            elif agent_status in {"failed", "stopped", "interrupted"}:
                status = agent_status
        finished = _now()
        self._write(root / "result.json", {**(result or {}), "run_id": run_id, "status": status, "finished_at": finished})
        self._write(root / "status.json", {"run_id": run_id, "started_at": job["started_at"], "updated_at": finished, "state": status, "execution": {"status": status}, "agent": {"current_step": len((result or {}).get("actions", [])), "max_steps": (result or {}).get("max_steps")}})

    def active_job_ids(self) -> list[str]:
        with self._lock:
            return [run_id for run_id, job in self._jobs.items() if job["process"].poll() is None]

    def status(self, job_id: str) -> dict:
        root = self.runs_dir / job_id
        status = json.loads((root / "status.json").read_text(encoding="utf-8")) if (root / "status.json").is_file() else {"status": "queued"}
        return {"job_id": job_id, "run_id": job_id, "status": status.get("state", "queued"), "execution_mode": self.mode}

    def stop(self, job_id: str) -> dict:
        with self._lock:
            job = self._jobs.get(job_id)
        if job and job["process"].poll() is None:
            job["process"].terminate()
        return {"job_id": job_id, "run_id": job_id, "status": "stopping", "execution_mode": self.mode}

