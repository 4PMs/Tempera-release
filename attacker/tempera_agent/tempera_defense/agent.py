"""Model-led defensive inspection of explicitly selected Docker service metadata."""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import requests
from dotenv import dotenv_values

from tempera.agent.coordination import (
    IntentRequest,
    PlanResult,
    TaskCoordinator,
    WorkerResult,
)
from tempera.db.tasks import TaskStore

KIND = "defense_agent"
_DATABASE = "defense-agent.sqlite3"
_OBJECTIVES = {
    "lifecycle": "Determine whether the selected service process is running or stopped.",
    "health": "Determine the selected service's configured Docker health check status.",
    "availability": "Check whether the service is running, then check Docker health if it is running.",
}
_LIFECYCLE = {"created", "running", "paused", "restarting", "removing", "exited", "dead"}
_HEALTH = {"starting", "healthy", "unhealthy", "not_configured", "not_running"}
_PROVIDERS = {
    "ollama_local": "http://127.0.0.1:11434",
    "ollama_cloud": "https://ollama.com",
}


class InvestigationError(ValueError):
    """A safe investigation error that can be displayed without provider payloads."""


class Ollama:
    def __init__(self, provider, model):
        self.endpoint = _PROVIDERS[provider]
        self.model = model
        self.headers = {}
        if provider == "ollama_cloud":
            key = os.environ.get("OLLAMA_API_KEY") or dotenv_values(Path.cwd() / ".env").get("OLLAMA_API_KEY")
            if not key:
                raise InvestigationError("Set OLLAMA_API_KEY to use Ollama Cloud")
            self.headers["Authorization"] = f"Bearer {key}"

    def ask(self, instructions: str, data: dict) -> dict:
        payload = {
            "model": self.model, "format": "json", "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": 256},
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(data, ensure_ascii=True)},
            ],
        }
        try:
            with requests.Session() as session:
                session.trust_env = False
                response = session.post(
                    f"{self.endpoint}/api/chat", json=payload, headers=self.headers,
                    timeout=(5, 35), allow_redirects=False,
                )
        except requests.RequestException:
            raise InvestigationError("Ollama could not be reached") from None
        if response.status_code != 200:
            raise InvestigationError(f"Ollama returned HTTP {response.status_code}")
        try:
            content = response.json()["message"]["content"]
            answer = json.loads(content)
        except (KeyError, TypeError, ValueError):
            raise InvestigationError("Ollama did not return a valid JSON answer") from None
        if not isinstance(answer, dict):
            raise InvestigationError("Ollama did not return a JSON object")
        return answer


def inspect_container(container: str, check: str) -> dict:
    # The command and endpoint are selected by the application, with the operator's
    # container identifier passed as one argument.
    if check not in ("lifecycle", "health"):
        raise InvestigationError("Invalid Docker status check")
    host = "npipe:////./pipe/dockerDesktopLinuxEngine" if os.name == "nt" else "unix:///var/run/docker.sock"
    try:
        result = subprocess.run(
            ["docker", "--host", host, "inspect", "--type=container", "--format",
             "{{.Id}} {{json .State}}", "--", container],
            capture_output=True, check=False, encoding="utf-8", timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        raise InvestigationError("Docker could not be reached") from None
    if result.returncode:
        raise InvestigationError("Docker could not read the selected container")
    source, _, document = result.stdout.strip().partition(" ")
    try:
        state = json.loads(document)
        if not isinstance(state, dict) or not re.fullmatch("[0-9a-f]{64}", source):
            raise ValueError
        if check == "lifecycle":
            value = state["Status"]
            allowed = _LIFECYCLE
        else:
            value = "not_running"
            if state["Status"] == "running":
                value = (state.get("Health") or {}).get("Status", "not_configured")
            allowed = _HEALTH
        if not isinstance(value, str) or value not in allowed:
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError):
        raise InvestigationError("Docker returned invalid status metadata") from None
    return {"source": source, "check": check, "observed": value,
            "observed_at": datetime.now(UTC).isoformat()}


@dataclass(frozen=True)
class DefenseAgent:
    workspace: Path
    container: str
    objective: str
    provider: str
    model: str

    @classmethod
    def load(cls, config_path: Path, config: dict) -> DefenseAgent:
        if set(config) != {"kind", "workspace", "container", "objective", "provider", "model"}:
            raise ValueError("Expected kind, workspace, container, objective, provider and model")
        if any(not isinstance(v, str) or not v.strip() for v in config.values()):
            raise ValueError("Agent settings must be nonempty strings")
        if config["kind"] != KIND or config["objective"] not in _OBJECTIVES:
            raise ValueError("Expected a defense_agent objective of lifecycle, health or availability")
        if config["provider"] not in _PROVIDERS:
            raise ValueError("Expected provider ollama_local or ollama_cloud")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", config["container"]):
            raise ValueError("Expected a Docker container name or ID")
        return cls(
            config_path.resolve().parent / config["workspace"], config["container"],
            config["objective"], config["provider"], config["model"],
        )

    def summary(self) -> dict:
        return {
            "kind": KIND, "workspace": str(self.workspace), "container": self.container,
            "objective": self.objective, "provider": self.provider, "model": self.model,
        }

    def run(self) -> dict:
        model = Ollama(self.provider, self.model)
        self.workspace.mkdir(parents=True, exist_ok=True)
        store = TaskStore(self.workspace / _DATABASE)
        task = store.create(f"Docker service check for {self.container}", _OBJECTIVES[self.objective])
        store.admit(task, ready=True)
        store.bootstrap(task, goals=[])

        observations = []
        calls = 0
        failure = None
        selected_check = None

        def ask(instructions, data):
            nonlocal calls
            calls += 1
            return model.ask(instructions, data)

        def plan(state):
            nonlocal selected_check
            if failure is not None:
                raise InvestigationError(failure)
            facts = [fact for fact in state["facts"] if fact["state"] == "confirmed"]
            evidence = [
                {"fact_id": fact["id"], "check": value["check"], "observed": value["observed"]}
                for fact, value in zip(facts, observations, strict=True)
            ]
            answer = ask(
                'Plan a Docker service status check. Return exactly {"check":"lifecycle"} for '
                'process state or {"check":"health"} for health status when evidence is missing. '
                'For the running-then-health objective collect lifecycle first, and collect health '
                'only if lifecycle is running. Once the objective is answered, return exactly '
                '{"action":"complete","evidence_id":N}, using the latest matching integer fact_id. '
                'A stopped process answers the running-then-health objective by itself. '
                'A not_configured or not_running health status is also a complete observation.',
                {"objective": _OBJECTIVES[self.objective], "evidence": evidence},
            )
            required = None
            if not evidence:
                required = "lifecycle" if self.objective == "availability" else self.objective
            elif self.objective == "availability" and len(evidence) == 1 and evidence[0]["observed"] == "running":
                required = "health"
            if required:
                if answer != {"check": required}:
                    raise InvestigationError("Planner did not select the required Docker check")
                selected_check = answer["check"]
                return PlanResult((IntentRequest(_OBJECTIVES[selected_check]),))

            fact = facts[-1]
            if (answer.get("action") != "complete" or set(answer) != {"action", "evidence_id"}
                    or type(answer["evidence_id"]) is not int or answer["evidence_id"] != fact["id"]):
                raise InvestigationError("Planner did not close the task with a valid evidence reference")
            return PlanResult(proofs=tuple((state["open_goal_ids"][0], row["id"]) for row in facts))

        def worker(_state, _intent):
            nonlocal failure
            try:
                target = observations[0]["source"] if observations else self.container
                evidence = inspect_container(target, selected_check)
                answer = ask(
                    'Record the observed state exactly as a categorical finding. '
                    'Return only {"observed":"<state from the evidence>"} and do not infer a cause.',
                    {"check": evidence["check"], "state": evidence["observed"]},
                )
                if answer != {"observed": evidence["observed"]}:
                    raise InvestigationError("Worker observation was unsupported by the Docker metadata")
            except InvestigationError as exc:
                failure = str(exc)
                raise
            observations.append(evidence)
            return WorkerResult(facts=(json.dumps(evidence),))

        try:
            status = TaskCoordinator(store, plan, worker).run(task, max_steps=6)
        except InvestigationError as exc:
            status = "failed"
            failure = str(exc)
        if status != "done":
            store.set_terminal(task, "failed")
        return {
            **self.summary(), "task_id": task, "status": store.show(task)["status"],
            "observations": observations, "model_calls": calls, "error": failure,
        }


def show_agent_task(workspace: Path, task_id: int) -> dict:
    if not 0 < task_id < 2**63:
        raise ValueError("Expected a positive task ID")
    database = workspace / _DATABASE
    if not database.is_file():
        raise ValueError("No defense agent database in this workspace")
    return TaskStore(database, readonly=True).show(task_id)
