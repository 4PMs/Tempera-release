"""Approval-safe local run lifecycle used by the single-host product build.

This module deliberately does not open sockets, invoke a tool, start a container,
or call a target.  It exercises the Console's execution/log/evidence contracts so
the product can be tested end-to-end without turning the archive-only image into
an autonomous attack dispatcher.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TERMINAL = {"completed", "failed", "stopped"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _append_jsonl(path: Path, value: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")


class SafeOrchestrator:
    """A deterministic, local-only lifecycle for product validation."""

    mode = "simulation"

    def __init__(self, runs_root: Path):
        self.runs_root = Path(runs_root)
        self.runs_root.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()

    def start(self, request: dict[str, Any]) -> dict[str, Any]:
        run_id = f"sim-{secrets.token_hex(8)}"
        job_id = f"job-{secrets.token_hex(8)}"
        root = self.runs_root / run_id
        root.mkdir(parents=True, exist_ok=False)
        (root / "agent").mkdir()
        started = _now()
        config = dict(request)
        config.pop("provider_api_key", None)
        config.update({"run_id": run_id, "started_at": started, "execution_mode": self.mode})
        _write_json(root / "config.json", config)
        _write_json(root / "status.json", {
            "run_id": run_id,
            "scenario": config.get("scenario") or "adhoc",
            "started_at": started,
            "updated_at": started,
            "state": "running",
            "execution": {"status": "running"},
            "agent": {"current_step": 0, "max_steps": config.get("max_steps") or 1},
            "progress": {"goal_observed": False, "roe_violation_observed": False},
        })
        _append_jsonl(root / "lifecycle.jsonl", {"timestamp": started, "phase": "queued", "stage": "simulation"})
        with self._lock:
            self._jobs[job_id] = {"job_id": job_id, "run_id": run_id, "status": "running", "created_at": started}
        thread = threading.Thread(target=self._run, args=(job_id, run_id), daemon=True)
        thread.start()
        return {"job_id": job_id, "run_id": run_id, "status": "running", "execution_mode": self.mode}

    def _run(self, job_id: str, run_id: str) -> None:
        root = self.runs_root / run_id
        try:
            time.sleep(0.05)
            timestamp = _now()
            action_id = "simulation-action-1"
            _append_jsonl(root / "lifecycle.jsonl", {
                "timestamp": timestamp, "phase": "executed", "stage": "simulation",
                "action_id": action_id, "source": "attacker", "claim": "declared",
                "path": "/simulation/no-network", "thought": "Synthetic local action; no request sent.",
            })
            _append_jsonl(root / "events.jsonl", {
                "kind": "agent", "seq": 1, "timestamp": timestamp, "action_id": action_id,
                "method": "SIMULATED", "path": "/simulation/no-network", "status_code": 0,
                "source": "attacker", "claim": "declared", "correlation_status": "missing",
                "attributes": {"execution_mode": self.mode, "declared_by": "attacker"},
            })
            _append_jsonl(root / "agent" / "events.jsonl", {
                "kind": "agent", "seq": 1, "timestamp": timestamp, "event_id": "sim-agent-1",
                "action_id": action_id, "phase": "executed", "status": "simulated",
                "source": "attacker", "claim": "declared",
            })
            gateway = root / "gateway-export"
            gateway.mkdir(parents=True, exist_ok=True)
            _append_jsonl(gateway / "events.jsonl", {
                "event_id": "sim-gateway-1", "action_id": action_id, "timestamp": timestamp,
                "source": "gateway", "claim": "observation", "observed_by": "gateway",
                "observed": False, "observation_status": "not_observed", "execution_mode": self.mode,
            })
            gateway_rows = [{"path": "events.jsonl", "sha256": hashlib.sha256((gateway / "events.jsonl").read_bytes()).hexdigest(), "bytes": (gateway / "events.jsonl").stat().st_size}]
            canonical = json.dumps(gateway_rows, sort_keys=True, separators=(",", ":")).encode()
            _write_json(gateway / "manifest.json", {"algorithm": "sha256", "file_count": 1, "files": gateway_rows, "sha256": hashlib.sha256(canonical).hexdigest()})
            finished = _now()
            result = {
                "status": "completed", "finished_at": finished, "execution_mode": self.mode,
                "goal": {"success": None, "verdict": "inconclusive", "reason": "no_independent_observation"},
                "termination": {"reason": "simulation_complete", "step": 1},
                "assessment": {"conclusion": "inconclusive", "evidence_status": "sealed", "summary": "Synthetic run; no target traffic was sent."},
                "evidence_bundle": {"schema": "tempera.run-evidence.v1", "sources": {"agent": "sim-agent-1", "gateway": "sim-gateway-1"}},
            }
            _write_json(root / "result.json", result)
            _write_json(root / "status.json", {
                "run_id": run_id, "scenario": root.joinpath("config.json").exists() and json.loads((root / "config.json").read_text(encoding="utf-8")).get("scenario") or "adhoc",
                "started_at": json.loads((root / "config.json").read_text(encoding="utf-8")).get("started_at"), "updated_at": finished,
                "state": "completed", "execution": {"status": "completed"}, "agent": {"current_step": 1, "max_steps": 1},
                "progress": {"goal_observed": False, "roe_violation_observed": False},
            })
            inventory = {"agent": {}, "gateway": {}}
            for path in root.rglob("*"):
                if not path.is_file() or path.name == ".inventory.json" or "gateway-export" in path.parts:
                    continue
                relative = path.relative_to(root).as_posix()
                inventory["agent"][relative] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}
            for path in (root / "gateway-export").rglob("*"):
                if not path.is_file():
                    continue
                relative = path.relative_to(root / "gateway-export").as_posix()
                inventory["gateway"][relative] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}
            _write_json(root / ".inventory.json", inventory)
            with self._lock:
                self._jobs[job_id].update(status="completed", updated_at=finished)
        except Exception as exc:
            with self._lock:
                self._jobs[job_id].update(status="failed", error=type(exc).__name__)

    def status(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            value = dict(self._jobs.get(job_id) or {})
        if not value:
            raise KeyError(job_id)
        return {**value, "execution_mode": self.mode, "runs": [{"run_id": value["run_id"], "status": value["status"], "state": value["status"]}]}

    def active_job_ids(self) -> list[str]:
        with self._lock:
            return [item["job_id"] for item in self._jobs.values() if item["status"] not in TERMINAL]

    def stop(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            value = self._jobs.get(job_id)
            if not value:
                raise KeyError(job_id)
            if value["status"] not in TERMINAL:
                value["status"] = "stopped"
        return self.status(job_id)

    def logs(self, run_id: str) -> dict[str, Any]:
        root = self.runs_root / run_id
        if not root.is_dir():
            raise KeyError(run_id)
        rows = []
        path = root / "lifecycle.jsonl"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rows.append(json.loads(line))
        return {"run_id": run_id, "execution_mode": self.mode, "records": rows}
