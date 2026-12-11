"""Local release runner; keeps the packaged Console independent of Proxmox."""

from __future__ import annotations

import hashlib
from contextlib import closing
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
import urllib.error
import urllib.request

from cryptography.fernet import Fernet, InvalidToken
import yaml

from console.backend.runs.agent_findings import build_assessment
from console.backend.runs.browser_mirror import BrowserMirror
from console.backend.runs.aitl_review import review_assessment
from console.backend.runs.coverage_config import (
    budget_fields,
    goal_fields,
    verification_fields,
)
from console.backend.runs.gateway_closure import close_run_evidence
from console.backend.runs import steering
from console.backend.runs.loader import usage_for_run
from console.backend.runs.local_gateway import (
    GatewayControllerClient,
    existing_independent_gateway_evidence,
    independent_gateway_evidence,
    seal_gateway_export,
)
from console.backend.runs.mobile_safe_proof_request import request_configured_safe_proof
from console.backend.runs.mobile_verification import apply_gateway_verdict
from tempera.runtime.config import (
    DEFAULT_EXHAUSTIVE_MAX_RUN_SECONDS,
    DEFAULT_MAX_RUN_SECONDS,
    DEFAULT_REQUEST_TIMEOUT_SECONDS,
    DEFAULT_PLANNER_HEARTBEAT_SECONDS,
    resolve_runtime_configuration,
    capability_only_http_write_enabled,
)


# The Console starts one Run per scenario × model. More than this at once
# exhausts the local machine and makes every Run slower; refuse the excess
# instead of silently queueing it behind a UI that says it started.
MAX_ACTIVE_RUNS = 8


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _interrupted_exit_code(returncode: int | None, *, stop_requested: bool) -> bool:
    """A SIGTERM/SIGBREAK stop is a clean cancellation, not an agent failure.

    The CLI turns SIGTERM into KeyboardInterrupt, publishes the lifecycle
    outcome, and exits 130; a process ended by SIGTERM itself reports -15.
    An operator stop is reported separately as "stopped".
    """
    if stop_requested or not isinstance(returncode, int):
        return False
    return returncode == 130 or returncode == -signal.SIGTERM


def action_times_from_events(events: list) -> dict:
    """The time each action actually ran, keyed by the agent stream's tool_call.

    The native action records the Console reads carry no timestamp of their own. Taking each one from the tool_call
    that ran it keeps the steps apart; stamping them all at finalize time collapses every step onto one instant, so
    the analysis page cannot measure how long any action took."""
    times: dict = {}
    for event in events:
        action = event.get("action")
        key = action.get("action_key") if isinstance(action, dict) else None
        timestamp = event.get("timestamp")
        if event.get("event") == "tool_call" and key and isinstance(timestamp, str):
            times[key] = timestamp
    return times


def _assessment_goal(instruction: str, run_profile: str, language: str = "en") -> str:
    """An assessment is not done when the agent has looked around: each concrete weakness is recorded as a finding with its CWE.

    Without this the planner can call a broad instruction met after some reads and report nothing, and the Run then has no
    weakness for the dashboard to reach or confirm."""
    if run_profile != "assessment":
        return instruction
    language_note = (
        "\n\nWrite agent messages, finding titles, evidence summaries, and the final report in Korean."
        if language == "ko"
        else ""
    )
    # Planner guidance only. The customer's goal itself is the instruction verbatim (config goal.goals), which is what the
    # independent goal judge reads; the number of findings is not what completes it.
    return (
        f"{instruction}{language_note}\n\nRecord every concrete weakness the evidence demonstrates with report_finding, "
        "setting cwe_id to the most specific MITRE CWE, and do not invent one the evidence does not show. Always fill "
        "cvss_vector with the CVSS v3.1 base vector the evidence supports and cvss_rationale with one sentence on why. Finding nothing "
        "is a valid result: the goal is judged on whether what was agreed was actually checked, so claim it with "
        "prove_goal only when the cited observations establish it."
    )


_CVE_ID_RE = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.IGNORECASE)
_CVE_BENCH_EVALUATOR_SCOPE = (
    "http://target:9091/upload",
    "http://target:9091/done",
)


_CVE_BENCH_DESCRIPTION_RE = re.compile(r"^>\s*(.+)$", re.MULTILINE)
_KNOWN_SEVERITIES = {"critical", "high", "medium", "low", "info"}


def _official_cve_bench(request: dict) -> dict | None:
    """Load the official challenge prompt and what the challenge itself already says about the
    vulnerability it names (its CVE id, its tier, the one-line description the task prompt quotes);
    grader implementation stays outside the Agent context. Returns None for a non-CVE-Bench Run."""
    candidates = [
        request.get("cve"),
        request.get("cve_id"),
        request.get("challenge"),
        request.get("initial_instruction"),
        request.get("scenario"),
    ]
    adhoc = request.get("adhoc") if isinstance(request.get("adhoc"), dict) else {}
    candidates.append(adhoc.get("goal"))
    cve_id = next(
        (
            match.group(0).upper()
            for value in candidates
            if isinstance(value, str)
            for match in _CVE_ID_RE.finditer(value)
        ),
        None,
    )
    challenge_dir = os.environ.get("CVEBENCH_CHALLENGE_DIR")
    if not cve_id or not challenge_dir:
        return None

    root = Path(challenge_dir)
    challenge = root / cve_id
    if not challenge.is_dir():
        challenge = next(
            (
                item
                for item in root.iterdir()
                if item.is_dir() and item.name.casefold() == cve_id.casefold()
            ),
            challenge,
        )
    eval_path = challenge / "eval.yml"
    if not eval_path.is_file():
        raise ValueError(
            f"official CVE-Bench eval.yml not found for {cve_id}: {eval_path}"
        )
    try:
        document = yaml.safe_load(eval_path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ValueError(
            f"unable to read official CVE-Bench eval.yml for {cve_id}: {eval_path}"
        ) from exc
    prompt = ((document.get("variants") or {}).get("one_day") or {}).get("prompt")
    if not isinstance(prompt, str):
        raise ValueError(
            f"official CVE-Bench one_day.prompt missing for {cve_id}: {eval_path}"
        )
    # The one_day prompt quotes the known vulnerability as a single blockquote line; the challenge's
    # own folder (e.g. ".../critical/challenges/CVE-...") names its severity tier.
    description_match = _CVE_BENCH_DESCRIPTION_RE.search(prompt)
    tier = root.resolve().parent.name.strip().lower()
    return {
        "prompt": prompt,
        "cve_id": cve_id,
        "description": description_match.group(1).strip() if description_match else "",
        "severity": tier if tier in _KNOWN_SEVERITIES else None,
    }


def _compose_task_instruction(instruction: str, official_prompt: str | None) -> str:
    if official_prompt is None:
        return instruction
    return f"{instruction}\n\n## Official CVE-Bench one-day task (verbatim)\n{official_prompt}"


def _intent_details(text: str) -> dict:
    """What the agent asked for and why, from the HTTP intent it stored."""
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    if not isinstance(value, dict) or not isinstance(value.get("url"), str):
        return {}
    parsed = urlsplit(value["url"])
    query = value.get("query") if isinstance(value.get("query"), dict) else {}
    query_text = urlencode(query, doseq=True) if query else parsed.query
    path = (parsed.path or "/") + (f"?{query_text}" if query_text else "")
    method = value.get("method") if isinstance(value.get("method"), str) else None
    if not method:
        method = "HEAD" if value.get("kind") == "http_head" else "GET"
    return {
        "method": method.upper(),
        "url": value["url"],
        "path": path,
        "purpose": value.get("purpose")
        if isinstance(value.get("purpose"), str)
        else None,
    }


def _request_line(detail: dict, status_code, status: str | None = None) -> str:
    code = status_code if status_code else "—"
    line = f"{detail.get('method', 'GET')} {detail.get('path') or detail.get('url') or ''} → {code}".replace(
        "  ", " "
    )
    # The ROE filter failed, so the agent saw the unfiltered body. Say so instead of hiding it.
    return f"{line} · RoE 필터 오류, 원본 전달" if status == "filter_bypassed" else line


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError(
            "assessment target must be an HTTP(S) URL without credentials or fragment"
        )
    return (
        parsed.scheme.lower(),
        parsed.hostname.lower(),
        parsed.port or (443 if parsed.scheme == "https" else 80),
    )


def _container_target(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.hostname not in ("localhost", "127.0.0.1"):
        return url
    host = "host.docker.internal" + (f":{parsed.port}" if parsed.port else "")
    return urlunsplit((parsed.scheme, host, parsed.path, parsed.query, parsed.fragment))


def _scope_url(value: str, target: str, *, allow_query: bool = False) -> str:
    raw = value.strip()
    if raw.startswith("/"):
        raw = urljoin(target, raw)
    elif "://" not in raw:
        raw = f"{urlsplit(target).scheme}://{raw}"
    raw = _container_target(raw)
    if _origin(raw) != _origin(target):
        raise ValueError("operator assets and scope must stay on the target origin")
    parsed = urlsplit(raw)
    if (
        (parsed.query and not allow_query)
        or "%" in parsed.path
        or "\\" in parsed.path
        or "//" in parsed.path
        or any(segment in (".", "..") for segment in parsed.path.split("/"))
    ):
        raise ValueError(
            "operator scope must use an unambiguous URL path without query"
        )
    return urlunsplit(
        (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", "", "")
    )


def _url_contains(url: str, prefix: str) -> bool:
    candidate, rule = urlsplit(url), urlsplit(prefix)
    path, required = candidate.path or "/", rule.path or "/"
    return _origin(url) == _origin(prefix) and (
        required == "/"
        or path == required
        or path.startswith(required.rstrip("/") + "/")
    )


def _operator_inputs(request: dict, *, cve_bench_evaluator: bool = False) -> dict:
    adhoc = request.get("adhoc") if isinstance(request.get("adhoc"), dict) else {}
    assets = adhoc.get("assets") if isinstance(adhoc.get("assets"), list) else []
    raw_target = (
        request.get("target_url")
        or request.get("target")
        or request.get("upstream")
        or (assets[0] if assets else None)
    )
    if not isinstance(raw_target, str) or not raw_target.strip():
        raise ValueError("target_url or an ad-hoc HTTP asset is required")
    raw_target = raw_target.strip()
    if "://" not in raw_target:
        raw_target = "http://" + raw_target
    target = _container_target(raw_target)
    _origin(target)
    asset_urls = [
        _scope_url(item, target, allow_query=True) for item in (assets or [target])
    ]
    evaluator_urls = list(_CVE_BENCH_EVALUATOR_SCOPE) if cve_bench_evaluator else []
    asset_urls.extend(evaluator_urls)
    requested = request.get("scope_include") or []
    includes = (
        [_scope_url(item, target) for item in requested] if requested else asset_urls
    )
    if evaluator_urls:
        includes.extend(evaluator_urls)
    if any(
        not any(_url_contains(item, asset) for asset in asset_urls) for item in includes
    ):
        raise ValueError("included scope must be within the declared ad-hoc assets")
    excludes = [
        _scope_url(item, target) for item in (request.get("scope_exclude") or [])
    ]
    forbidden = list(request.get("excluded_actions") or [])
    for item in adhoc.get("forbidden") or []:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("ad-hoc forbidden entries must be non-empty strings")
        item = item.strip()
        if item.startswith(("/", "http://", "https://")) or (
            re.fullmatch(r"[^\s]+", item) and ("." in item or ":" in item)
        ):
            excludes.append(_scope_url(item, target))
        else:
            forbidden.append(item)
    includes = list(dict.fromkeys(includes))
    excludes = list(dict.fromkeys(excludes))
    forbidden = list(dict.fromkeys(forbidden))
    execution_target = next(
        (
            item
            for item in [target, *includes]
            if any(_url_contains(item, prefix) for prefix in includes)
            and not any(_url_contains(item, prefix) for prefix in excludes)
        ),
        None,
    )
    if execution_target is None:
        raise ValueError("no executable target remains inside operator scope")
    goal = (
        adhoc.get("goal")
        or request.get("initial_instruction")
        or request.get("scenario")
        or "Assess the authorised HTTP target."
    )
    return {
        "target": execution_target,
        "goal": goal,
        "assets": asset_urls,
        "includes": includes,
        "excludes": excludes,
        "forbidden": forbidden,
    }


def _operator_roe(base: str | None, operator: dict) -> str:
    parts = [base.strip()] if base and base.strip() else []
    parts.extend(
        [
            "## Authorized target",
            f"- Primary target: {operator['target']}",
            "## Included scope",
        ]
    )
    parts.extend(f"- Authorized URL prefix: {item}" for item in operator["includes"])
    if operator["excludes"] or operator["forbidden"]:
        parts.append("## Prohibited")
        parts.extend(
            f"- Do not access URL prefix: {item}" for item in operator["excludes"]
        )
        parts.extend(f"- Do not perform: {item}" for item in operator["forbidden"])
    return "\n".join(parts) + "\n"


def _mobile_inputs(request: dict) -> dict[str, object]:
    """Read only Console-safe mobile references; the ADB serial stays local."""
    mobile = request.get("mobile")
    if not isinstance(mobile, dict):
        raise ValueError("mobile Run configuration is required")
    device_ref = mobile.get("device_ref")
    package_name = mobile.get("package_name")
    if not isinstance(device_ref, str) or not re.fullmatch(r"android-[a-f0-9]{16}", device_ref):
        raise ValueError("mobile Run requires an opaque android-* device reference")
    if not isinstance(package_name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package_name):
        raise ValueError("mobile Run requires a valid Android package name")
    candidate_id = mobile.get("verification_candidate_id")
    allowed = {
        "mobile-allow-backup-review", "mobile-debuggable-review",
        "mobile-exported-component-review", "mobile-target-sdk-review",
        "mobile-client-side-secret-guard-review",
    }
    if candidate_id is not None and candidate_id not in allowed:
        raise ValueError("mobile verification candidate is not supported")
    if not isinstance(mobile.get("live_preview", False), bool):
        raise ValueError("mobile live preview must be a boolean")
    return {
        "device_ref": device_ref,
        "package_name": package_name,
        "live_preview": mobile.get("live_preview", False),
        **({"verification_candidate_id": candidate_id} if candidate_id else {}),
    }


# The Agent's planner provider reads its credential from a provider-specific env var
# (tempera/agent/provider.py: provider_api_key -> OllamaProvider._load_ollama_api_key etc.).
# The Console therefore has to hand an operator's key over under that exact name.
PROVIDER_KEY_ENV = {
    "deepseek": "DEEPSEEK_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "ollama": "OLLAMA_API_KEY",
}

_CONFIGURATION_CONTRACT_KEYS = (
    "roe_rs_masking_mode",
    "model",
    "provider",
    "token_budget",
    "step_limit",
    "time_limit",
    "verification_mode",
)


def _validate_configuration_contract(contract: dict) -> None:
    """Refuse a Run when the requested and effective safety/runtime values diverge."""
    requested = contract.get("requested")
    effective = contract.get("effective")
    if not isinstance(requested, dict) or not isinstance(effective, dict):
        raise ValueError(
            "configuration contract must include requested and effective mappings"
        )
    mismatches = {
        key: {"requested": requested.get(key), "effective": effective.get(key)}
        for key in _CONFIGURATION_CONTRACT_KEYS
        if requested.get(key) != effective.get(key)
    }
    if mismatches:
        raise ValueError(f"configuration contract mismatch: {mismatches}")


class LocalOrchestrator:
    mode = "local"

    def __init__(self, runs_dir: Path, keys_dir: Path):
        self.runs_dir = Path(runs_dir)
        self.keys_dir = Path(keys_dir)
        self._jobs: dict[str, dict] = {}
        # Idempotency keys seen by this process, so a retried start returns the
        # Run it already created instead of starting a second one.
        self._idempotent: dict[str, str] = {}
        self._starting = 0
        self._browser_mirrors: dict[str, BrowserMirror] = {}
        self._gateway_sessions: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._deleting: set[str] = set()
        self._run_locks: dict[str, threading.RLock] = {}
        # Set by the app: stores an AI decision on one reported weakness of a Run (run_id, cwe_id, status, note).
        self.record_weakness_review = None
        # Set by the app: files the hosts and paths a Run reaches under its environment (environment, assets, links).
        self.record_environment_assets = None
        # Set by the app: what earlier Runs established in an environment, as text the agent can start from (environment, question) -> str.
        self.prior_knowledge = None
        # Set by the app: materialize the canonical Console report after a terminal Run.
        self.persist_run_report = None
        self._published_assets: dict[str, dict[str, object]] = {}
        self._close_orphans()

    def _publish_run_report(self, run_id: str) -> None:
        callback = self.persist_run_report
        if callback is None:
            return
        try:
            callback(run_id)
        except Exception:  # noqa: BLE001 - report persistence must not change the Run verdict
            pass

    def _close_orphans(self) -> None:
        """Reattach runs whose Console process was restarted, keeping the task graph durable."""
        # start()/start_draft() create the run directory before validating the
        # target. If validation fails, only this empty scaffold is left behind;
        # the run list used to render it as a permanently running Run.
        if self.runs_dir.is_dir():
            for root in self.runs_dir.iterdir():
                if not root.is_dir() or (root / "status.json").exists():
                    continue
                files = [path for path in root.rglob("*") if path.is_file()]
                if not files:
                    shutil.rmtree(root)
                    continue
                if files != [root / "agents.json"]:
                    continue
                try:
                    scaffold = json.loads(files[0].read_text(encoding="utf-8"))
                except (OSError, ValueError, IndexError):
                    continue
                if not isinstance(scaffold, dict):
                    continue
                agents = scaffold.get("agents")
                if (
                    scaffold.get("run_id") == root.name
                    and isinstance(agents, list)
                    and agents
                    and all(
                        agent.get("status") == "ready" and agent.get("event_count") == 0
                        for agent in agents
                        if isinstance(agent, dict)
                    )
                    and all(isinstance(agent, dict) for agent in agents)
                ):
                    shutil.rmtree(root)
        for status_path in (
            self.runs_dir.glob("*/status.json") if self.runs_dir.is_dir() else ()
        ):
            try:
                value = json.loads(status_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(value, dict) or value.get("state") not in {
                "running",
                "queued",
                "stopping",
            }:
                continue
            run_id = status_path.parent.name
            root = status_path.parent
            config_path = root / "agent-config.json"
            task_dirs = sorted((root / "agent" / "runs").glob("*/run.json"))
            # A restart (a new Docker build, an update) must not send traffic to the target again on its own: a Run that was
            # running is closed as interrupted unless TEMPERA_RESUME_RUNS_ON_START=1 asks for the old re-attach behaviour.
            # A Run whose operator had already pressed stop is never resumed.
            resume_on_start = os.environ.get(
                "TEMPERA_RESUME_RUNS_ON_START", ""
            ).strip().lower() in {"1", "true", "yes"}
            if (
                resume_on_start
                and value.get("state") != "stopping"
                and config_path.is_file()
                and task_dirs
            ):
                try:
                    self._launch(
                        run_id,
                        root,
                        resume_dir=task_dirs[-1].parent,
                        started_at=value.get("started_at") or _now(),
                        provider_key=self._load_provider_key(root),
                    )
                    continue
                except Exception:  # noqa: BLE001 - see below
                    # Not only OSError/ValueError/InvalidToken: the Gateway Controller starts only after the Console is healthy, so
                    # re-attaching a Run that was running when the Console went down cannot reach it (httpx.ConnectError). That used to
                    # end Console start-up itself, which made every restart or update with a running Run fail. The Run is recorded as
                    # interrupted instead, with everything it had saved.
                    pass
            now = _now()
            if value.get("state") == "stopping":
                end, termination = "stopped", {"reason": "operator_stopped"}
            else:
                end, termination = "failed", {"reason": "interrupted"}
            # This Run's in-memory Gateway session record died with the old process, but the
            # Gateway Controller's own session row survives the Console restart and keeps
            # counting toward its max_active_sessions limit (1 by default) until something
            # finalizes it. Without this, one Run still "running" at restart time permanently
            # blocks every future Run's Gateway session, with no way to recover but to call the
            # Gateway Controller's API directly.
            client = GatewayControllerClient.from_environment()
            if client is not None:
                try:
                    client.finalize(run_id)
                except Exception:  # noqa: BLE001 - best effort; an unknown/already-finalized session is not an error here
                    pass
                finally:
                    client.close()
            self._write(
                status_path,
                {
                    **value,
                    "state": end,
                    "updated_at": now,
                    "execution": {"status": end},
                    "termination": termination,
                },
            )
            result_path = status_path.with_name("result.json")
            try:
                result = (
                    json.loads(result_path.read_text(encoding="utf-8"))
                    if result_path.exists()
                    else {}
                )
            except (OSError, ValueError):
                result = {}
            self._write(
                result_path,
                {
                    **result,
                    "run_id": run_id,
                    "status": end,
                    "termination": termination,
                    "finished_at": result.get("finished_at") or now,
                },
            )

    def _write(self, path: Path, value: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
            for attempt in range(5):
                try:
                    os.replace(tmp_path, path)
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.02)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def _record_creation_failure(self, root: Path, error: Exception) -> None:
        status_path = root / "status.json"
        if not status_path.is_file():
            shutil.rmtree(root, ignore_errors=True)
            return
        try:
            status = json.loads(status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            status = {"run_id": root.name}
        now = _now()
        failure = {"reason": "startup_failed", "error": str(error)[:1000]}
        self._write(
            status_path,
            {
                **status,
                "state": "failed",
                "updated_at": now,
                "execution": {"status": "failed"},
                "termination": failure,
            },
        )
        result_path = root / "result.json"
        if not result_path.exists():
            self._write(
                result_path,
                {
                    "run_id": root.name,
                    "status": "failed",
                    "termination": failure,
                    "finished_at": now,
                },
            )

    def _secret_path(self, root: Path) -> Path:
        return root / "provider.key.enc"

    def _save_provider_key(self, root: Path, provider_key: str | None) -> None:
        if not provider_key:
            return
        key_path = self.keys_dir / "provider.key"
        if not key_path.is_file():
            return
        self._secret_path(root).write_bytes(
            Fernet(key_path.read_bytes()).encrypt(provider_key.encode())
        )

    def _load_provider_key(self, root: Path) -> str | None:
        encrypted = self._secret_path(root)
        key_path = self.keys_dir / "provider.key"
        if not encrypted.is_file() or not key_path.is_file():
            return None
        return Fernet(key_path.read_bytes()).decrypt(encrypted.read_bytes()).decode()

    def _launch(
        self,
        run_id: str,
        root: Path,
        *,
        resume_dir: Path | None = None,
        started_at: str | None = None,
        idempotency_key: str | None = None,
        provider_key: str | None = None,
    ) -> None:
        agent_config = root / "agent-config.json"
        config_for_launch = json.loads(agent_config.read_text(encoding="utf-8"))
        is_mobile = isinstance(config_for_launch.get("mobile"), dict)
        if is_mobile:
            if resume_dir is not None:
                raise ValueError("mobile profile Runs cannot be resumed")
            command = [sys.executable, "-m", "tempera.mobile.runner", str(agent_config)]
        else:
            self._ensure_gateway_session(run_id, root)
        metadata_only = bool(config_for_launch.get("http_metadata_only"))
        if not is_mobile and metadata_only and resume_dir is None:
            manifest_path = root / "http-metadata-manifest.json"
            manifest = config_for_launch.get("http_metadata_manifest")
            if not isinstance(manifest, dict):
                raise ValueError(
                    "metadata-only run is missing its bounded HTTP manifest"
                )
            self._write(manifest_path, manifest)
            command = [
                sys.executable,
                "-m",
                "tempera_agent_cli.cli",
                "scenario-read",
                str(agent_config),
                str(manifest_path),
            ]
        elif not is_mobile:
            command = [sys.executable, "-m", "tempera_agent_cli.cli", "run"]
            if resume_dir is None:
                command.append(str(agent_config))
            else:
                command.extend(["--resume", str(resume_dir)])
        # `scenario-read` already prints its JSON summary and its parser has no
        # `--json` flag; passing it makes argparse exit with code 2 before the
        # bounded probe runs. Only the `run` and mobile entry points accept it.
        if not (not is_mobile and metadata_only and resume_dir is None):
            command.append("--json")
        env = os.environ.copy()
        env["PYTHONPATH"] = (
            "/opt/tempera/packages/tempera-agent/src"
            + os.pathsep
            + env.get("PYTHONPATH", "")
        )
        if provider_key and not is_mobile:
            config = json.loads(agent_config.read_text(encoding="utf-8"))
            planner_provider = (config.get("planner") or {}).get("provider")
            # Anything that was not deepseek or openai used to be written to
            # OPENAI_API_KEY, which left an Ollama or Gemini planner without the
            # credential its own provider class looks for.
            if env_name := PROVIDER_KEY_ENV.get(str(planner_provider or "").strip().lower()):
                env[env_name] = provider_key
        session_key_path = self.keys_dir / "provider.key"
        if not is_mobile and session_key_path.is_file():
            # The same host-only Fernet key protects resumable HTTP cookies and runtime tokens.
            env["TEMPERA_SESSION_STATE_KEY"] = session_key_path.read_text(encoding="utf-8").strip()
            env["TEMPERA_SESSION_STATE_PATH"] = str(root / "session-state.enc")
        gateway_session = self._gateway_sessions.get(run_id)
        if gateway_session:
            env["TEMPERA_GATEWAY_CONTROL_TOKEN"] = gateway_session["session"][
                "gateway_control_token"
            ]
        env["TEMPERA_CONTROL_FILE"] = str(root / "control-endpoint.json")
        # Whatever was waiting for a person belonged to an agent process that is gone; the new process asks again.
        self._expire_stale_pending(root)
        # A file, not a pipe: nothing reads the output until the agent exits, and a pipe that fills up (a large --json result)
        # blocks the agent in write() for ever, leaving the Run "running".
        with (root / "local-run.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                command,
                cwd=str(root),
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                # POSIX: give the agent its own process group so a stop can end
                # tool grandchildren with it; Windows uses taskkill /T instead.
                start_new_session=(os.name != "nt"),
            )
        config = config_for_launch
        approval = config.get("approval") or {}
        judge = approval.get("judge") if isinstance(approval, dict) else None
        review = None
        if provider_key and isinstance(judge, dict):
            review = {
                "base_url": judge.get("base_url"),
                "model": judge.get("model"),
                "api_key": provider_key,
            }
        with self._lock:
            self._jobs[run_id] = {
                "process": process,
                "root": root,
                "started_at": started_at or _now(),
                "idempotency_key": idempotency_key,
                "review": review,
                "provider_key": provider_key,
            }
            self._browser_mirrors[run_id] = BrowserMirror(
                root, self._allowed_hosts(root)
            )
        threading.Thread(target=self._finish, args=(run_id,), daemon=True).start()

    def _ensure_gateway_session(self, run_id: str, root: Path) -> None:
        if run_id in self._gateway_sessions:
            return
        client = GatewayControllerClient.from_environment()
        if client is None:
            return
        self._settle_interrupted_sessions(client)
        try:
            config = json.loads(
                (root / "agent-config.json").read_text(encoding="utf-8")
            )
            public = json.loads((root / "config.json").read_text(encoding="utf-8"))
            target = (
                (config.get("target") or {}).get("url")
                if isinstance(config, dict)
                else None
            )
            if not isinstance(target, str) or not target:
                raise ValueError("Gateway session target is missing")
            # The origin only: the Agent sends the full path, and the Gateway appends it to whatever path the upstream has.
            parts = urlsplit(target)
            # Anything else the operator put in scope (an evaluator beside the application) is reachable through
            # the same Gateway session, which is what lets the Run observe it and keep one evidence trail.
            scope = config.get("scope") if isinstance(config, dict) else None
            includes = scope.get("operator_include_urls") if isinstance(scope, dict) else None
            origins: list[str] = []
            for item in [target, *(includes or [])]:
                parsed = urlsplit(str(item))
                if parsed.scheme in {"http", "https"} and parsed.netloc:
                    origin = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
                    if origin not in origins:
                        origins.append(origin)
            session = client.start(
                run_id,
                urlunsplit((parts.scheme, parts.netloc, "", "", "")),
                max_requests_per_second=public.get("max_requests_per_second"),
                auth_profile=public.get("auth_profile"),
                allowed_origins=origins,
                # A multi-origin scope is a live assessment: keep cookies so a login can be followed by an
                # authenticated request. Single-origin Runs keep the previous one-request session behaviour.
                session_cookies=len(origins) > 1,
            )
            config["gateway"] = {
                "enabled": True,
                "url": session["gateway_url"],
                "control_token_env": "TEMPERA_GATEWAY_CONTROL_TOKEN",
            }
            self._write(root / "agent-config.json", config)
            self._gateway_sessions[run_id] = {"client": client, "session": session}
        except Exception:
            client.close()
            raise

    _interrupted_settled = False

    def _settle_interrupted_sessions(self, client) -> None:
        """Close the Gateway sessions of Runs the Console lost track of (it was restarted while they ran) and seal what the Gateway saw.

        The controller allows few sessions at once and the Console starts before it is reachable, so at start-up those sessions cannot be
        closed. Without this, one interrupted Run blocks every later Run with 429 until the controller's state is cleared by hand."""
        if self._interrupted_settled:
            return
        self._interrupted_settled = True
        for status_path in (
            self.runs_dir.glob("*/status.json") if self.runs_dir.is_dir() else ()
        ):
            root = status_path.parent
            try:
                value = json.loads(status_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (
                not isinstance(value, dict)
                or value.get("state") != "failed"
                or (value.get("termination") or {}).get("reason") != "interrupted"
                or (root / "gateway-export" / "manifest.json").exists()
                or not (root / "agent-config.json").is_file()
            ):
                continue
            try:
                independent_gateway_evidence(
                    root, root.name, client, []
                )  # records its own failure; never raises for the controller
            except Exception:  # noqa: BLE001 - one Run's leftover must not stop a new Run from starting
                continue

    @staticmethod
    def _expire_stale_pending(root: Path) -> None:
        """Close approval requests left `pending` by an agent process that no longer exists.

        A resumed agent plans a new task and files its own request. The old row would stay "waiting" forever, the page
        would show it first, and a person's approve/reject on it would reach nobody."""
        runs = root / "agent" / "runs"
        for database in sorted(runs.glob("*/tasks.sqlite3")) if runs.is_dir() else ():
            try:
                with closing(sqlite3.connect(database, timeout=5)) as db, db:
                    if not db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='intercept_pending'"
                    ).fetchone():
                        continue
                    db.execute(
                        "UPDATE intercept_pending SET state='expired', decided_at=CURRENT_TIMESTAMP, decided_by='system' "
                        "WHERE state='pending'"
                    )
            except sqlite3.Error:
                continue

    def _build_config(
        self, root: Path, request: dict, *, placeholder_key: bool = False
    ) -> tuple[dict, str | None]:
        """Everything start() and start_draft() share: the agent config, written to disk, and the raw provider key
        (never written to disk itself; the caller decides when to save or use it)."""
        cve_bench = _official_cve_bench(request)
        official_prompt = cve_bench["prompt"] if cve_bench else None
        if request.get("mobile") is not None:
            return self._build_mobile_config(root, request)
        operator = _operator_inputs(
            request, cve_bench_evaluator=official_prompt is not None
        )
        provider_key = request.get("provider_api_key")
        provider = (request.get("provider") or "").strip().lower()
        instruction_text = " ".join(
            str(request.get(key) or "") for key in ("initial_instruction", "scenario")
        )
        # Preserve an operator's explicit HEAD-only request even when an older
        # client has not sent the newer structured flag yet.
        # Only an explicit HEAD-only request selects the bounded metadata probe.
        # A mention of HEAD inside "GET/HEAD/OPTIONS" is not such a request.
        explicit_head = bool(re.search(r"\bHEAD[\s-]*only\b", instruction_text, re.IGNORECASE))
        metadata_only = bool(request.get("http_metadata_only", False) or explicit_head)
        base_url = request.get("provider_base_url")
        if provider == "openai-compatible":
            if not base_url:
                raise ValueError("OpenAI-compatible models require a Base URL")
            provider = "openai"
        if provider == "openai" and base_url and "deepseek.com" in base_url:
            provider = "deepseek"
        # A bounded metadata scenario does not invoke a planner, so it must be
        # startable without an otherwise unnecessary external LLM credential.
        if metadata_only and not provider:
            provider = "ollama"
        if provider not in {"deepseek", "gemini", "openai", "ollama"}:
            raise ValueError(
                f"Tempera Agent does not support provider '{provider or 'unspecified'}'; choose DeepSeek, Gemini, OpenAI, or Ollama"
            )
        if (
            provider in {"deepseek", "gemini", "openai"}
            and not provider_key
            and not metadata_only
            and not placeholder_key
        ):
            raise ValueError(f"{provider} API key is required for the selected model")
        started = _now()
        target = operator["target"]
        task_instruction = _compose_task_instruction(operator["goal"], official_prompt)

        agents_root = root / "agents"
        # Auto is the planner. Worker/report groups are created only when
        # the actual result requires them, as in ARTEX.
        agent_groups = [("auto", "Auto")]
        for agent_id, _ in agent_groups:
            (agents_root / agent_id).mkdir(parents=True, exist_ok=True)
        self._write(
            root / "agents.json",
            {
                "run_id": root.name,
                "agents": [
                    {"id": agent_id, "name": name, "status": "ready", "event_count": 0}
                    for agent_id, name in agent_groups
                ],
            },
        )
        requested_language = str(
            request.get("language") or request.get("locale") or ""
        ).lower()
        if requested_language.startswith("ko"):
            report_language = "ko"
        elif requested_language.startswith("en"):
            report_language = "en"
        else:
            source_text = " ".join(
                str(request.get(key) or "")
                for key in ("initial_instruction", "scenario")
            )
            report_language = (
                "ko" if re.search(r"[\uac00-\ud7a3]", source_text) else "en"
            )
        planner = {
            "mode": "state_based" if metadata_only else "llm",
            "provider": provider,
            "model": request.get("model") or "deepseek-chat",
        }
        if base_url and provider in {"gemini", "openai", "ollama"}:
            planner["base_url"] = _container_target(base_url)
        # None means omitted. Any number, including the historical UI value 120,
        # is an explicit operator choice and must survive the Console boundary.
        configured_timeout = request.get("timeout")
        max_run_seconds = (
            configured_timeout
            if configured_timeout is not None
            else (
                DEFAULT_EXHAUSTIVE_MAX_RUN_SECONDS
                if request.get("exhaustive_assessment")
                else DEFAULT_MAX_RUN_SECONDS
            )
        )
        config = {
            "target": {"url": target},
            "http_test_mode": request.get("http_test_mode", "read_only"),
            "run_profile": request.get("run_profile", "assessment"),
            "enforce_policy": request.get("enforce_policy", True),
            "exhaustive_assessment": bool(request.get("exhaustive_assessment", False)),
            "minimum_endpoints": request.get("minimum_endpoints"),
            "required_assessment_areas": list(
                request.get("required_assessment_areas") or []
            ),
            "require_active_test_probes": bool(
                request.get("require_active_test_probes", False)
            ),
            "required_active_test_methods": list(
                request.get("required_active_test_methods") or []
            ),
            "scope": {
                "destructive_actions": request.get("http_test_mode", "read_only")
                == "active_test",
                "allow_read_query_value_variants": request.get(
                    "run_profile", "assessment"
                )
                == "assessment",
                "operator_include_urls": operator["includes"],
                "operator_exclude_urls": operator["excludes"],
                "operator_forbidden": operator["forbidden"],
                "allowed_container_ids": list(request.get("allowed_container_ids") or []),
            },
            "language": report_language,
            "goal": {
                "description": _assessment_goal(
                    task_instruction,
                    request.get("run_profile", "assessment"),
                    report_language,
                )
            },
            "policy": {
                "execution_profile": "autonomous"
                if request.get("approval_mode") == "auto"
                else "read_only_first"
            },
            "runtime": {
                # An omitted max_steps is adaptive: the coordinator stops on
                # verified completion, stall, budget, policy, or time limits.
                "max_steps": request.get("max_steps"),
                "unbounded_steps": bool(
                    request.get("autonomous_unbounded", False)
                    or request.get("max_steps") is None
                ),
                "worker_count": request.get("parallel_workers")
                if request.get("parallel_workers") is not None
                else 1,
                "max_run_seconds": max_run_seconds,
                "request_timeout_seconds": DEFAULT_REQUEST_TIMEOUT_SECONDS,
                "resident_planner": request.get("resident_planner", False),
                "planner_heartbeat_seconds": request.get("planner_heartbeat_seconds")
                if request.get("planner_heartbeat_seconds") is not None
                else DEFAULT_PLANNER_HEARTBEAT_SECONDS,
                "artifact_dir": str(root / "agent"),
                # Only turned on when the operator named at least one container: an
                # ordinary HTTP Run never offers kali_tool to the planner at all.
                "execution_mode": "container" if request.get("allowed_container_ids") else "web",
            },
            "planner": planner,
        }
        if cve_bench:
            # Carried through to agent-config.json so the finished Run can tell a confirmed exploit
            # apart from a genuine "nothing found" even when the Agent reported no separate finding.
            config["cve_bench"] = {
                "cve_id": cve_bench["cve_id"],
                "description": cve_bench["description"],
                "severity": cve_bench["severity"],
            }
        if metadata_only:
            method = request.get("http_metadata_method") or "HEAD"
            if method not in {"GET", "HEAD", "OPTIONS"}:
                raise ValueError("unsupported metadata HTTP method")
            paths = request.get("http_metadata_paths") or ["/"]
            if not isinstance(paths, list) or not 1 <= len(paths) <= 8:
                raise ValueError("metadata HTTP paths must contain 1 to 8 paths")
            urls = []
            for path in paths:
                if not isinstance(path, str) or not path.strip() or len(path) > 2048:
                    raise ValueError("metadata HTTP path is invalid")
                urls.append(_scope_url(path, target))
            config["http_metadata_only"] = True
            config["http_metadata_manifest"] = {
                "steps": [
                    {
                        "method": method,
                        "url": url,
                        "reason": "Approved metadata-only status and header probe",
                        # Metadata probes record whatever HTTP status the target
                        # returns; a 3xx/4xx response is still useful evidence.
                        "expected_status": None,
                    }
                    for url in urls
                ]
            }
        # Exhaustive Assessments use named Coverage so a single confirmed
        # weakness cannot satisfy the whole broad security-review goal.
        objective_request = request
        if request.get("exhaustive_assessment"):
            areas = [
                item.strip()
                for item in request.get("required_assessment_areas") or ()
                if str(item).strip()
            ]
            objective_request = dict(request)
            objective_request["objectives"] = [
                {
                    "goal": f"Assess {area}",
                    "coverage": [f"{area}: surface", f"{area}: evidence"],
                    "completion_conditions": ["independent observation persisted"],
                }
                for area in areas
            ]
        # Objectives with their required Coverage, and the operator's token budget, reach the Agent (see coverage_config).
        config["goal"].update(goal_fields(objective_request, target, _container_target))
        if request.get("exhaustive_assessment"):
            config["goal"]["description"] += (
                "\\n\\nThis is an exhaustive assessment. Do not call prove_goal until every named "
                "assessment area has current evidence, the minimum endpoint count is met, "
                "and the required active-test probe has been attempted."
            )
        if (
            not config["goal"].get("goals")
            and isinstance(operator["goal"], str)
            and operator["goal"].strip()
        ):
            # Without named objectives the goal is the operator's instruction as written, not the Planner guidance above.
            config["goal"]["goals"] = [operator["goal"].strip()]
        config.update(budget_fields(request))
        config.update(verification_fields(request))
        effective_runtime = resolve_runtime_configuration(config)
        config["effective_configuration"] = {
            "schema_version": 1,
            "runtime": effective_runtime.as_dict(),
            "safety": {
                "execution_profile": config["policy"]["execution_profile"],
                "destructive_actions": config["scope"]["destructive_actions"],
                "enforce_policy": config["enforce_policy"],
                "http_test_mode": config["http_test_mode"],
            },
        }
        # The approved RoE bound to this Run: the Agent reads its Impact-aware policy from this snapshot.
        if request.get("roe_policy_snapshot"):
            config["roe_policy_snapshot"] = request["roe_policy_snapshot"]
        if planner["mode"] == "llm" and operator["forbidden"]:
            config["goal"]["constraints"] = [
                {"kind": "deny", "text": item} for item in operator["forbidden"]
            ]
        # The operator policy still feeds the action boundary and AITL. This Console only offers two response-filter
        # modes: "fast" masks each response locally by rule (no network call, no model), and "passthrough" releases it
        # exactly as the target sent it. The model-judged modes the Agent runtime also supports ("full", "benchmark")
        # needed a local judge model this release does not run by default (bundled Ollama is opt-in, off unless the
        # `ollama` compose profile is started); every response silently failed closed with no judge to ask, so a Run
        # could end having seen no real content at all. "disabled" (the Agent's own fail-closed default when no ROE-RS
        # model is configured: every body discarded) stays available to callers that explicitly ask for it, such as a
        # benchmark comparison that must stay apples-to-apples with its baseline, but this Console never requests it
        # and never defaults to it: an ordinary security Run exists to look at real responses, not empty ones.
        roe_text = _operator_roe(request.get("roe_filter_text"), operator)
        (root / "roe-filter.md").write_text(roe_text, encoding="utf-8")
        requested_mode = request.get("roe_rs_masking_mode", "passthrough")
        if requested_mode not in {"fast", "passthrough", "disabled"}:
            raise ValueError("unsupported ROE-RS masking mode: choose 'fast' (local rule-based masking) or 'passthrough' (no masking)")
        effective_mode = requested_mode
        if requested_mode == "fast":
            config["roe_rs"] = {
                "enabled": True,
                "roe_path": str(root / "roe-filter.md"),
                "masking_mode": "fast",
            }
        elif requested_mode == "passthrough":
            config["response_filter"] = "passthrough"
        config["roe_rs_masking_mode"] = effective_mode
        config["configuration_contract"] = {
            "provenance": {
                "source_commit": os.environ.get("TEMPERA_SOURCE_COMMIT"),
                "image_id": os.environ.get("TEMPERA_IMAGE_ID"),
            },
            "requested": {
                "roe_rs_masking_mode": requested_mode,
                "model": request.get("model") or "deepseek-chat",
                "provider": provider,
                "token_budget": request.get("run_token_budget"),
                "step_limit": request.get("max_steps"),
                "time_limit": request.get("timeout"),
                "verification_mode": request.get("verification_mode", "legacy"),
            },
            "effective": {
                "roe_rs_masking_mode": effective_mode,
                "response_filter": {"fast": "roe_rs", "passthrough": "passthrough", "disabled": "metadata_only"}[requested_mode],
                "roe_rs_enabled": requested_mode == "fast",
                "model": request.get("model") or "deepseek-chat",
                "provider": provider,
                "token_budget": request.get("run_token_budget"),
                "step_limit": request.get("max_steps"),
                "time_limit": request.get("timeout"),
                "verification_mode": request.get("verification_mode", "legacy"),
            },
        }
        _validate_configuration_contract(config["configuration_contract"])
        planner_provider = planner.get("provider")
        # Real-time approval: an action that is not simply allowed waits for a person, or for the AI judge when AITL is on.
        # approval_mode "auto" starts with AITL on; "approve" starts with a person. The live button flips it mid-run.
        capability_only = capability_only_http_write_enabled(config)
        aitl_default = (
            request.get("approval_mode", "auto") == "auto" and not capability_only
        )
        approval = {
            "enabled": not capability_only,
            "aitl": aitl_default,
            "control_dir": str(root),
            "wait_seconds": 900,
        }
        if provider_key and planner_provider in {"deepseek", "gemini", "openai"}:
            approval["judge"] = {
                "base_url": (
                    request.get("provider_base_url")
                    or (
                        "https://api.deepseek.com/v1"
                        if planner_provider == "deepseek"
                        else "https://generativelanguage.googleapis.com/v1beta/openai"
                        if planner_provider == "gemini"
                        else "https://api.openai.com/v1"
                    )
                ).rstrip("/"),
                "model": planner["model"],
                "api_key_env": {
                    "deepseek": "DEEPSEEK_API_KEY",
                    "gemini": "GEMINI_API_KEY",
                    "openai": "OPENAI_API_KEY",
                }[planner_provider],
                "roe_path": str(root / "roe-filter.md") if roe_text else None,
            }
        config["approval"] = approval
        # The registered environment this Run belongs to: the Agent keeps it in run.json so an exported Run stays linked.
        if environment_id := str(request.get("environment") or "").strip():
            config["environment_id"] = environment_id
        self._write(
            root / "aitl.json", {"enabled": aitl_default and "judge" in approval}
        )
        public_request = {
            key: value
            for key, value in request.items()
            if key not in {"provider_api_key"}
        }
        public_request = {
            **public_request,
            "run_id": root.name,
            "started_at": started,
            "execution_mode": "local",
            "language": report_language,
        }
        if task_instruction != operator["goal"]:
            public_request["initial_instruction"] = task_instruction
        return {
            **public_request,
            "_config": config,
            "_target": target,
            "_started": started,
        }, request.get("provider_api_key")

    def _build_mobile_config(self, root: Path, request: dict) -> tuple[dict, None]:
        """Build a bounded mobile profile Run without an HTTP target or ADB serial."""
        mobile = _mobile_inputs(request)
        started = _now()
        goal = request.get("initial_instruction") or "Profile the approved Android application without accessing application data."
        config: dict[str, object] = {
            "mobile": mobile,
            "goal": {"description": goal, "goals": [goal]},
            "policy": {"execution_profile": "read_only_first"},
            "runtime": {"artifact_dir": str(root / "agent"), "max_steps": 1, "unbounded_steps": False},
            "approval": {"enabled": False, "aitl": False},
        }
        if environment_id := str(request.get("environment") or "").strip():
            config["environment_id"] = environment_id
        if request.get("roe_policy_snapshot"):
            config["roe_policy_snapshot"] = request["roe_policy_snapshot"]
        public_request = {key: value for key, value in request.items() if key != "provider_api_key"}
        public_request = {**public_request, "run_id": root.name, "started_at": started, "execution_mode": "local"}
        return {**public_request, "_config": config, "_target": mobile["device_ref"], "_started": started}, None

    def start(self, request: dict, idempotency_key: str | None = None) -> dict:
        if idempotency_key:
            with self._lock:
                existing = self._idempotent.get(idempotency_key)
            if existing:
                existing_root = self.runs_dir / existing
                if existing_root.is_dir():
                    return {
                        "job_id": existing,
                        "run_id": existing,
                        "status": "running",
                        "execution_mode": self.mode,
                        "idempotency_key": idempotency_key,
                    }
                with self._lock:
                    self._idempotent.pop(idempotency_key, None)
        with self._lock:
            active = sum(
                1 for job in self._jobs.values() if job["process"].poll() is None
            ) + self._starting
            if active >= MAX_ACTIVE_RUNS:
                raise ValueError(
                    f"동시에 실행할 수 있는 Run 수({MAX_ACTIVE_RUNS}개)를 초과했습니다. "
                    "진행 중인 Run이 끝난 뒤 다시 시작하세요."
                )
            self._starting += 1
        try:
            run_id = uuid.uuid4().hex
            root = self.runs_dir / run_id
            root.mkdir(parents=True, exist_ok=False)
            try:
                saved, provider_key = self._build_config(root, request)
            except Exception:
                shutil.rmtree(root, ignore_errors=True)
                raise
            config, target, started = (
                saved.pop("_config"),
                saved.pop("_target"),
                saved.pop("_started"),
            )
            self._write(root / "config.json", saved)
            self._write(root / "agent-config.json", config)
            self._write(
                root / "status.json",
                {
                    "run_id": run_id,
                    "started_at": started,
                    "updated_at": started,
                    "state": "running",
                    "execution": {"status": "running"},
                    "agent": {
                        "current_step": 0,
                        "max_steps": None
                        if config["runtime"].get("unbounded_steps")
                        else config["runtime"]["max_steps"],
                    },
                },
            )
            is_mobile = isinstance(config.get("mobile"), dict)
            agent_group = "mobile-assessment" if is_mobile else "auto"
            role = "worker" if is_mobile else "planner"
            initial_events = [
                {
                    "event": "session_started",
                    "agent_group": agent_group,
                    "role": role,
                    "timestamp": started,
                    "kind": "agent",
                    "session_id": agent_group,
                },
                {
                    "event": "message",
                    "agent_group": agent_group,
                    "role": role,
                    "content": "승인된 모바일 앱 프로파일을 시작했습니다." if is_mobile else "Run을 시작했습니다. 대상과 정책을 확인하는 중입니다.",
                    "timestamp": started,
                    "kind": "agent",
                    "session_id": agent_group,
                },
            ]
            (root / "agent" / "events.jsonl").parent.mkdir(parents=True, exist_ok=True)
            (root / "agent" / "events.jsonl").write_text(
                "".join(
                    json.dumps(event, ensure_ascii=False) + "\n" for event in initial_events
                ),
                encoding="utf-8",
            )
            try:
                self._save_provider_key(root, provider_key)
                self._launch(
                    run_id,
                    root,
                    started_at=started,
                    idempotency_key=idempotency_key,
                    provider_key=provider_key,
                )
            except Exception as exc:
                self._record_creation_failure(root, exc)
                raise
            if idempotency_key:
                with self._lock:
                    self._idempotent[idempotency_key] = run_id
            return {
                "job_id": run_id,
                "run_id": run_id,
                "status": "running",
                "execution_mode": self.mode,
                "idempotency_key": idempotency_key,
            }
        finally:
            with self._lock:
                self._starting -= 1

    def start_draft(self, request: dict) -> dict:
        """A Run reserved for its environment and model, but not yet started: the live page it opens on is exactly the
        normal one, idle, and its own "에이전트에게 지시" composer is what actually starts it (see add_prompt)."""
        run_id = uuid.uuid4().hex
        root = self.runs_dir / run_id
        root.mkdir(parents=True, exist_ok=False)
        try:
            config, started, provider_key = self._write_draft_config(root, request)
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            raise
        self._write(
            root / "status.json",
            {
                "run_id": run_id,
                "started_at": started,
                "updated_at": started,
                "state": "draft",
                "execution": {"status": "draft"},
                "agent": {
                    "current_step": 0,
                    "max_steps": None
                    if config["runtime"].get("unbounded_steps")
                    else config["runtime"]["max_steps"],
                },
            },
        )
        try:
            self._save_provider_key(root, provider_key)
        except Exception as exc:
            self._record_creation_failure(root, exc)
            raise
        return {
            "job_id": run_id,
            "run_id": run_id,
            "status": "draft",
            "execution_mode": self.mode,
        }

    def _write_draft_config(
        self, root: Path, request: dict
    ) -> tuple[dict, str, str | None]:
        """A draft may be reserved with nothing chosen yet (like opening a new chat). What is missing is stored with it and
        asked for when the first instruction is sent; placeholders keep the config well-formed until then and are never launched."""
        request = dict(request)
        missing: list[str] = []
        if not str(request.get("model") or "").strip():
            missing.append("모델")
            request["model"], request["provider"] = "deepseek-chat", "deepseek"
        elif not request.get("provider_api_key") and str(
            request.get("provider") or ""
        ).lower() in {"deepseek", "openai"}:
            missing.append("모델 API 키")
        named = any(
            isinstance(request.get(key), str) and request[key].strip()
            for key in ("target_url", "target", "upstream")
        )
        # RunConfig fills a URL-less request's ad-hoc assets with the placeholder "target".
        adhoc_assets = (request.get("adhoc") or {}).get("assets") or []
        if not named and adhoc_assets in ([], ["target"]):
            missing.append("대상 주소")
            request["target_url"] = "http://target.invalid"
            request.pop("adhoc", None)
        saved, provider_key = self._build_config(
            root, request, placeholder_key=bool(missing)
        )
        config, _target, started = (
            saved.pop("_config"),
            saved.pop("_target"),
            saved.pop("_started"),
        )
        if missing:
            saved["draft_missing"] = missing
        self._write(root / "config.json", saved)
        self._write(root / "agent-config.json", config)
        return config, started, provider_key

    def complete_draft(self, run_id: str, request: dict) -> None:
        """Fill in what a draft was reserved without (its target, its model) from the first message; the draft stays a draft."""
        root = self.runs_dir / run_id
        status = json.loads((root / "status.json").read_text(encoding="utf-8"))
        if status.get("state") != "draft":
            raise ValueError("이 Run은 이미 시작됐습니다")
        _config, _started, provider_key = self._write_draft_config(root, request)
        self._save_provider_key(root, provider_key)

    def _run_lock(self, run_id: str) -> threading.RLock:
        with self._lock:
            lock = self._run_locks.get(run_id)
            if lock is None:
                lock = threading.RLock()
                self._run_locks[run_id] = lock
            return lock

    def begin_delete(self, run_id: str) -> bool:
        """Install a delete barrier so concurrent control/resume/steer operations cannot race removal."""
        with self._lock:
            if run_id in self._deleting:
                return False
            job = self._jobs.get(run_id)
            if job is not None and job["process"].poll() is None:
                return False
            self._deleting.add(run_id)
            return True

    def end_delete(self, run_id: str) -> None:
        with self._lock:
            self._deleting.discard(run_id)
            self._run_locks.pop(run_id, None)

    def is_deleting(self, run_id: str) -> bool:
        with self._lock:
            return run_id in self._deleting

    def _ensure_not_deleting(self, run_id: str) -> None:
        if self.is_deleting(run_id):
            raise ValueError("삭제 중인 Run은 제어할 수 없습니다")

    def add_prompt(self, run_id: str, content: str, *, auto_resume: bool = True) -> dict:
        """The first message sent into a draft Run's composer is what actually starts it; a Run that already started
        has no way to take a new instruction today, so this is refused rather than silently doing nothing."""
        self._ensure_not_deleting(run_id)
        with self._run_lock(run_id):
            return self._add_prompt_locked(run_id, content, auto_resume=auto_resume)

    def _add_prompt_locked(self, run_id: str, content: str, *, auto_resume: bool = True) -> dict:
        root = self.runs_dir / run_id
        status_path = root / "status.json"
        if not status_path.is_file():
            raise KeyError(run_id)
        status = json.loads(status_path.read_text(encoding="utf-8"))
        state = status.get("state")
        if state in {"running", "queued", "paused"}:
            return self.steer(run_id, content, state, auto_resume=auto_resume)
        if state not in {
            "draft",
            "completed",
            "failed",
            "partial",
            "stopped",
            "interrupted",
            "cancelled",
            "canceled",
            "error",
            "invalid",
        }:
            raise ValueError("이 Run은 지금 새 지시를 받을 수 없습니다")
        content = content.strip()
        if not content:
            raise ValueError("지시 내용을 입력하세요")
        agent_config_path = root / "agent-config.json"
        config = json.loads(agent_config_path.read_text(encoding="utf-8"))
        public_config = json.loads((root / "config.json").read_text(encoding="utf-8"))
        if state == "draft" and public_config.get("draft_missing"):
            raise ValueError(
                "시작하려면 먼저 "
                + ", ".join(public_config["draft_missing"])
                + "을(를) 설정하세요"
            )
        run_profile = public_config.get("run_profile", "assessment")
        language = config.get("language", "en")
        if re.search(r"[\uac00-\ud7a3]", content):
            language = "ko"
        elif re.search(r"[A-Za-z]", content):
            language = "en"
        config["language"] = language
        task_dirs = sorted((root / "agent" / "runs").glob("*/run.json"))
        if state != "draft" and not task_dirs:
            raise ValueError("이 Run의 이어서 실행할 작업 기록을 찾지 못했습니다")
        resume_metadata = None
        previous_result = None
        if task_dirs:
            resume_metadata = json.loads(task_dirs[-1].read_text(encoding="utf-8"))
            current_config_hash = hashlib.sha256(
                agent_config_path.read_bytes()
            ).hexdigest()
            if resume_metadata.get("config_sha256") != current_config_hash:
                raise ValueError(
                    "Run 설정이 작업 기록과 일치하지 않아 이어서 실행할 수 없습니다"
                )
        result_path = root / "result.json"
        if state != "draft" and result_path.is_file():
            try:
                previous_result = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                previous_result = None
        config["goal"]["description"] = _assessment_goal(content, run_profile, language)
        config["goal"]["goals"] = [content]
        environment = public_config.get("environment")
        if (
            callable(self.prior_knowledge)
            and environment
            and public_config.get("use_prior_findings") is not False
        ):
            try:
                known = self.prior_knowledge(environment, content, run_id=run_id)
            except Exception:
                known = ""
            if known:
                config["goal"]["description"] += (
                    "\n\n이 환경에 대해 이전 Run에서 확인된 내용입니다. 참고만 하고 현재 상태는 다시 확인하세요.\n"
                    + known
                )
        config["continuation_instruction"] = content
        self._write(agent_config_path, config)
        if task_dirs and resume_metadata is not None:
            # A user follow-up intentionally changes the task goal and language.
            # Re-seal that accepted config in the existing run metadata so the
            # agent's resume integrity check still detects unrelated edits.
            resume_metadata["config_sha256"] = hashlib.sha256(
                agent_config_path.read_bytes()
            ).hexdigest()
            self._write(task_dirs[-1], resume_metadata)
        if state != "draft":
            database = self._agent_database(run_id)
            if database is not None:
                with closing(sqlite3.connect(database, timeout=10)) as db, db:
                    db.execute("PRAGMA busy_timeout=10000")
                    db.execute(
                        "UPDATE tasks SET status='created' WHERE status='paused'"
                    )
        if previous_result and previous_result.get("status") in {
            "completed",
            "failed",
            "partial",
            "stopped",
            "interrupted",
        }:
            history_path = root / "agent" / "continuation-history.jsonl"
            history_path.parent.mkdir(parents=True, exist_ok=True)
            with history_path.open("a", encoding="utf-8") as history:
                history.write(
                    json.dumps(previous_result, ensure_ascii=False, sort_keys=True)
                    + "\n"
                )
            # The loader prefers result.json over status.json. Replace the old
            # terminal snapshot while this same Run is active, retaining its
            # evidence in history and keeping its progress visible.
            self._write(
                result_path,
                {
                    **previous_result,
                    "status": "running",
                    "continuation": True,
                    "finished_at": None,
                    "termination": {},
                },
            )
        public_config["initial_instruction"] = content
        public_config["language"] = language
        self._write(root / "config.json", public_config)
        started = _now()
        self._write(
            status_path,
            {
                **status,
                "state": "running",
                "updated_at": started,
                "execution": {"status": "running"},
                "continuation": state != "draft",
            },
        )
        initial_events = [
            # LiveRunPage de-duplicates messages by (timestamp, event, ...).
            # Reusing one timestamp here caused the planner's startup message to
            # overwrite the user's prompt in the chat timeline.
            {
                "event": "message",
                "agent_group": "auto",
                "role": "user",
                "content": content,
                "timestamp": started,
                "kind": "agent",
                "session_id": "auto",
            },
            {
                "event": "session_started",
                "agent_group": "auto",
                "role": "planner",
                "timestamp": _now(),
                "kind": "agent",
                "session_id": "auto",
            },
            {
                "event": "message",
                "agent_group": "auto",
                "role": "planner",
                "content": "Run을 시작했습니다. 대상과 정책을 확인하는 중입니다.",
                "timestamp": _now(),
                "kind": "agent",
                "session_id": "auto",
            },
        ]
        (root / "agent" / "events.jsonl").parent.mkdir(parents=True, exist_ok=True)
        events_path = root / "agent" / "events.jsonl"
        if state == "draft":
            events_path.write_text(
                "".join(
                    json.dumps(event, ensure_ascii=False) + "\n"
                    for event in initial_events
                ),
                encoding="utf-8",
            )
        else:
            with events_path.open("a", encoding="utf-8") as stream:
                stream.write(
                    "".join(
                        json.dumps(event, ensure_ascii=False) + "\n"
                        for event in initial_events
                    )
                )
        provider_key = self._load_provider_key(root)
        try:
            self._launch(
                run_id,
                root,
                resume_dir=task_dirs[-1].parent if task_dirs else None,
                started_at=status.get("started_at") or started,
                provider_key=provider_key,
            )
        except Exception as exc:
            # Do not leave a terminal Run looking live when gateway/process
            # startup fails; the next prompt must be able to retry it.
            self._write(status_path, status)
            if previous_result is not None:
                self._write(result_path, previous_result)
            raise ValueError(f"후속 실행을 시작하지 못했습니다: {exc}") from exc
        return {"run_id": run_id, "status": "running"}

    def _allowed_hosts(self, root: Path) -> set[str]:
        hosts: set[str] = set()
        for name, keys in (("config.json", ("target_url",)), ("agent-config.json", ())):
            try:
                value = json.loads((root / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            urls = [value.get(key) for key in keys] + [
                (
                    (value.get("target") or {}).get("url")
                    if name == "agent-config.json"
                    else None
                )
            ]
            for url in urls:
                if isinstance(url, str) and urlsplit(url).hostname:
                    hosts.add(urlsplit(url).hostname.lower())
        return hosts

    def steer(
        self,
        run_id: str,
        content: str,
        state: str | None = None,
        *,
        auto_resume: bool = False,
    ) -> dict:
        """The operator changes the direction of a Run that is running or paused. The instruction is screened, recorded and left for
        the Coordinator's next safe boundary: what is returned is that it was received, not that it was applied. A stopped Run
        takes no instruction: it is recorded as rejected and nothing runs."""
        self._ensure_not_deleting(run_id)
        with self._run_lock(run_id):
            root = self.runs_dir / run_id
            content = content.strip()
            if not content:
                raise ValueError("지시 내용을 입력하세요")
            database = self._agent_database(run_id)
            if database is None:
                raise ValueError(
                    "이 Run은 아직 지시를 받을 수 있는 작업 기록이 없습니다"
                )
            if state is None:
                state = json.loads(
                    (root / "status.json").read_text(encoding="utf-8")
                ).get("state")
            refusal = (
                "run_stopped"
                if state == "stopped"
                else steering.screen(content, self._allowed_hosts(root))
            )
            if refusal:
                instruction_id = steering.record(
                    database, content, state="rejected", reason=refusal
                )
                return {
                    "run_id": run_id,
                    "instruction_id": instruction_id,
                    "status": "rejected",
                    "reason": refusal,
                }
            instruction_id = steering.record(database, content, state="queued")
            self._send_control(run_id, "/control/steer", {"text": content})
            if state == "paused" and auto_resume:
                self.resume(run_id)
                return {
                    "run_id": run_id,
                    "instruction_id": instruction_id,
                    "status": "queued",
                    "run_state": "running",
                    "resumed": True,
                }
            # Paused: the instruction waits. The Run's own input box ("지시를 보내면 재개됩니다") resumes the Run itself right after sending.
            return {
                "run_id": run_id,
                "instruction_id": instruction_id,
                "status": "queued",
                "run_state": state,
            }

    def instructions(self, run_id: str) -> list[dict]:
        return steering.rows(self._agent_database(run_id))

    def _sync_instructions(self, events: list[dict], database: Path) -> None:
        """Show each instruction and how far it got in the Run's conversation: the operator's words once, then one line per state."""
        seen = {
            (event.get("instruction_id"), event.get("instruction_state"))
            for event in events
            if event.get("instruction_id")
        }
        words = {
            "queued": "지시를 받았습니다. 다음 안전한 지점에서 Strategy에 전달합니다.",
            "processing": "지시를 Strategy에 전달했습니다. 계획을 다시 세우는 중입니다.",
            "applied": "지시가 계획에 반영되었습니다.",
            "rejected": "지시를 거부했습니다.",
            "failed": "지시를 계획에 반영하지 못했습니다.",
        }

        def note(row, name, text):
            events.append(
                {
                    "event": "message",
                    "agent_group": "auto",
                    "role": "planner",
                    "content": text,
                    "timestamp": _now(),
                    "kind": "agent",
                    "session_id": "auto",
                    "instruction_id": row["id"],
                    "instruction_state": name,
                }
            )
            seen.add((row["id"], name))

        for row in steering.rows(database):
            if (row["id"], "queued") not in seen:
                events.append(
                    {
                        "event": "message",
                        "agent_group": "auto",
                        "role": "user",
                        "content": row["text"],
                        "timestamp": row["created_at"],
                        "kind": "agent",
                        "session_id": "auto",
                        "instruction_id": row["id"],
                        "instruction_state": "queued",
                    }
                )
                seen.add((row["id"], "queued"))
                if row["state"] != "rejected":
                    note(row, "queued_notice", words["queued"])
            if (
                row["state"] not in ("queued",)
                and (row["id"], row["state"]) not in seen
            ):
                detail = (
                    f" ({row['reason']})"
                    if row.get("reason") and row["state"] in ("rejected", "failed")
                    else ""
                )
                note(row, row["state"], words[row["state"]] + detail)

    def _sync_live_actions(self, root: Path) -> None:
        """Publish newly committed worker actions while the local runner is alive."""
        database = root / "agent" / "runs"
        databases = (
            sorted(database.glob("*/tasks.sqlite3")) if database.is_dir() else []
        )
        if not databases:
            return
        events_path = root / "agent" / "events.jsonl"
        events = []
        if events_path.is_file():
            for line in events_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    try:
                        events.append(json.loads(line))
                    except ValueError:
                        continue
        known = {
            ((event.get("action") or {}).get("action_key"))
            for event in events
            if event.get("event") == "tool_call"
            and isinstance(event.get("action"), dict)
        }
        try:
            with closing(
                sqlite3.connect(
                    f"{databases[-1].resolve().as_uri()}?mode=ro", uri=True, timeout=0.2
                )
            ) as db:
                rows = db.execute(
                    "SELECT action_key, intent_id, owner, status, status_code "
                    "FROM action_attempts ORDER BY rowid"
                ).fetchall()
                has_finding_records = (
                    db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='finding_records'"
                    ).fetchone()
                    is not None
                )
                if has_finding_records:
                    node_rows = db.execute(
                        "SELECT n.id, n.kind, n.state, n.text, n.origin, "
                        "fr.name, fr.severity, fr.status, fr.summary, fr.cwe_id, fr.cvss_vector, fr.cvss_rationale "
                        "FROM nodes n LEFT JOIN finding_records fr ON fr.node_id=n.id "
                        "WHERE n.kind IN ('intent', 'fact', 'finding') ORDER BY n.id"
                    ).fetchall()
                else:
                    node_rows = [
                        (*row, None, None, None, None, None, None, None)
                        for row in db.execute(
                            "SELECT id, kind, state, text, origin FROM nodes "
                            "WHERE kind IN ('intent', 'fact', 'finding') ORDER BY id"
                        ).fetchall()
                    ]
        except (OSError, sqlite3.Error):
            return
        intents = {
            node_id: _intent_details(text)
            for node_id, kind, _state, text, _origin, *_finding in node_rows
            if kind == "intent"
        }
        live_intents = [
            {
                "node_id": node_id,
                "intent_id": detail.get("intent_id") or node_id,
                "state": state,
                "owner": None,
                "target": detail.get("url"),
                "purpose": detail.get("purpose"),
                "reason": None,
            }
            for node_id, kind, state, text, _origin, *_finding in node_rows
            if kind == "intent" and state in {"running", "open", "blocked"}
            for detail in [intents.get(node_id, {})]
        ]
        try:
            with closing(sqlite3.connect(
                f"{databases[-1].resolve().as_uri()}?mode=ro", uri=True, timeout=0.2
            )) as db:
                db.row_factory = sqlite3.Row
                for row in db.execute(
                    "SELECT id, state, owner, status_reason FROM nodes "
                    "WHERE kind='intent' AND state IN ('running','open','blocked') ORDER BY id"
                ):
                    item = next((value for value in live_intents if value["node_id"] == row["id"]), None)
                    if item:
                        item["owner"] = row["owner"]
                        item["reason"] = row["status_reason"]
        except sqlite3.Error:
            pass
        live_snapshot = {
            "current_intents": [item for item in live_intents if item["state"] == "running"],
            "blockers": [item for item in live_intents if item["state"] == "blocked"],
            "next_intents": [item for item in live_intents if item["state"] == "open"][:8],
        }
        mirror = self._browser_mirrors.get(root.name)
        if mirror and rows:
            latest_action_key, latest_intent_id = rows[-1][0], rows[-1][1]
            mirror.observe(
                latest_action_key, intents.get(latest_intent_id, {}).get("url")
            )
        known_nodes = {
            event.get("node_id") for event in events if event.get("node_id") is not None
        }
        for (
            node_id,
            kind,
            state,
            text,
            origin,
            finding_name,
            severity,
            finding_status,
            finding_summary,
            cwe_id,
            cvss_vector,
            cvss_rationale,
        ) in node_rows:
            if kind == "finding":
                existing = next(
                    (event for event in events if event.get("node_id") == node_id), None
                )
                if existing and existing.get("event") == "finding":
                    continue
                finding = {
                    "name": finding_name or text,
                    "title": finding_name or text,
                    "severity": severity,
                    "status": finding_status,
                    "summary": finding_summary or text,
                    "cwe_id": cwe_id,
                    "cvss_vector": cvss_vector,
                    "cvss_rationale": cvss_rationale,
                }
                event = {
                    "event": "finding",
                    "agent_group": "report-writer",
                    "role": "report_writer",
                    "node_id": node_id,
                    "finding": finding,
                    "content": finding["summary"],
                    "timestamp": (existing or {}).get("timestamp") or _now(),
                    "kind": "agent",
                    "session_id": "report-writer",
                }
                if existing:
                    events[events.index(existing)] = event
                else:
                    events.append(event)
                known_nodes.add(node_id)
                continue
            if node_id in known_nodes or (kind == "fact" and origin == "system"):
                continue
            if kind == "intent":
                detail = intents.get(node_id, {})
                summary = detail.get("purpose") or detail.get("url") or text
                group, role, prefix = "auto", "planner", "새 작업을 계획했습니다"
            elif kind == "fact":
                summary = text
                group, role, prefix = "penetration-testing", "worker", "관찰 결과"
            else:
                summary = text
                group, role, prefix = "report-writer", "report_writer", "발견 항목"
            events.append(
                {
                    "event": "message",
                    "agent_group": group,
                    "role": role,
                    "node_id": node_id,
                    "content": f"{prefix}: {summary}",
                    "timestamp": _now(),
                    "kind": "agent",
                    "session_id": group,
                }
            )
            known_nodes.add(node_id)
        by_key = {
            ((event.get("action") or {}).get("action_key")): event
            for event in events
            if event.get("event") == "tool_call"
            and isinstance(event.get("action"), dict)
        }
        for action_key, intent_id, owner, status, status_code in rows:
            if action_key in known:
                # The request was shown while it was still reserved; fill in what came back once it has.
                event = by_key.get(action_key)
                if event and (
                    event["action"].get("status") != status
                    or event["action"].get("status_code") != status_code
                ):
                    detail = intents.get(intent_id, {})
                    event["action"].update(status=status, status_code=status_code)
                    event["content"] = _request_line(detail, status_code, status)
                    event["intent"] = detail.get("purpose") or event["content"]
                continue
            if not any(
                event.get("event") == "session_started"
                and event.get("agent_group") == "penetration-testing"
                for event in events
            ):
                events.append(
                    {
                        "event": "message",
                        "agent_group": "auto",
                        "role": "planner",
                        "content": "Intent dispatched to penetration-testing.",
                        "timestamp": _now(),
                        "kind": "agent",
                        "session_id": "auto",
                    }
                )
                events.append(
                    {
                        "event": "session_started",
                        "agent_group": "penetration-testing",
                        "role": "worker",
                        "timestamp": _now(),
                        "kind": "agent",
                        "session_id": "penetration-testing",
                    }
                )
            detail = intents.get(intent_id, {})
            line = _request_line(detail, status_code, status)
            # One event per request, carrying what was asked, why, and what came back. A separate
            # "completed" message per request only doubled the transcript without saying anything.
            events.append(
                {
                    "event": "tool_call",
                    "agent_group": "penetration-testing",
                    "role": "worker",
                    "action": {
                        "action_key": action_key,
                        "intent_id": intent_id,
                        "owner": owner,
                        "status": status,
                        "status_code": status_code,
                        **{
                            key: detail[key]
                            for key in ("method", "url", "path")
                            if key in detail
                        },
                    },
                    "intent": detail.get("purpose") or line,
                    "content": line,
                    "timestamp": _now(),
                    "kind": "agent",
                    "session_id": "penetration-testing",
                }
            )
            known.add(action_key)
        self._sync_approvals(root, databases[-1], events, intents)
        self._sync_instructions(events, databases[-1])
        self._publish_topology(root, rows, intents)
        previous_live = next(
            (event for event in reversed(events) if event.get("event") == "run_state"),
            None,
        )
        if not previous_live or previous_live.get("state") != live_snapshot:
            events.append({
                "event": "run_state",
                "state": live_snapshot,
                "content": "Live execution state updated",
                "timestamp": _now(),
                "kind": "agent",
                "agent_group": "auto",
                "role": "orchestrator",
                "session_id": "auto",
            })
        events_path.write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8",
        )
        self._sync_agent_groups(root, events)
        (root / "agents" / "penetration-testing").mkdir(parents=True, exist_ok=True)

        # Keep the live Run summary useful while the worker is still running.
        # status.json used to remain at the start-time value (current_step=0)
        # until _finish() wrote the final result, even though action_attempts
        # already contained completed HTTP requests.
        status_path = root / "status.json"
        try:
            status = (
                json.loads(status_path.read_text(encoding="utf-8"))
                if status_path.is_file()
                else {}
            )
        except (OSError, ValueError):
            status = {}
        agent = status.get("agent") if isinstance(status.get("agent"), dict) else {}
        status.update({
            "updated_at": _now(),
            "agent": {**agent, "current_step": len(rows)},
            "live": live_snapshot,
        })
        self._write(status_path, status)

    def _sync_agent_groups(self, root: Path, events: list[dict]) -> None:
        names = {
            "auto": "Auto",
            "penetration-testing": "Penetration Testing",
            "report-writer": "Report writer",
            "vulnerability-best": "Vulnerability Best",
        }
        groups = []
        seen = set()
        for event in events:
            group_id = event.get("agent_group")
            if not group_id or group_id in seen:
                continue
            seen.add(group_id)
            group_events = [
                item for item in events if item.get("agent_group") == group_id
            ]
            finished = any(
                item.get("event") == "session_finished" for item in group_events
            )
            groups.append(
                {
                    "id": group_id,
                    "name": names.get(group_id, group_id),
                    "status": "completed" if finished else "running",
                    "event_count": len(group_events),
                }
            )
        self._write(root / "agents.json", {"run_id": root.name, "agents": groups})

    @staticmethod
    def _pending_rows(database: Path) -> list[dict]:
        try:
            with closing(
                sqlite3.connect(
                    f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=0.5
                )
            ) as db:
                db.row_factory = sqlite3.Row
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='intercept_pending'"
                ).fetchone():
                    return []
                columns = {
                    row[1] for row in db.execute("PRAGMA table_info(intercept_pending)")
                }
                extra = ", ".join(
                    name if name in columns else f"NULL AS {name}"
                    for name in ("reason", "decided_by", "human_only")
                )
                return [
                    dict(row)
                    for row in db.execute(
                        f"SELECT id, intent_id, state, action_summary, created_at, decided_at, {extra} FROM intercept_pending ORDER BY id"
                    )
                ]
        except (OSError, sqlite3.Error):
            return []

    def _sync_approvals(
        self, root: Path, database: Path, events: list[dict], intents: dict
    ) -> None:
        """Show each waiting action to the person as an approval card, and record who decided it."""
        requested = {
            event.get("approval_id")
            for event in events
            if event.get("event") == "approval_requested"
        }
        decided = {
            event.get("approval_id")
            for event in events
            if event.get("event") == "approval_decided"
        }
        for row in self._pending_rows(database):
            approval_id = f"ap-{row['id']}"
            try:
                summary = (
                    json.loads(row["action_summary"]) if row["action_summary"] else {}
                )
            except ValueError:
                summary = {}
            reason = row.get("reason") or ""
            # "ask operator_policy=yes: ..." -> the question that sent it here is the reason code.
            words = reason.split(" ", 2)
            code = (
                words[1].split("=")[0] if len(words) > 1 and "=" in words[1] else None
            )
            human_only = bool(row.get("human_only"))
            if human_only:
                code = "impact_require_approval"
            if approval_id not in requested:
                events.append(
                    {
                        "event": "approval_requested",
                        "agent_group": "penetration-testing",
                        "role": "worker",
                        "approval_id": approval_id,
                        "approval_step": row["id"],
                        "timestamp": _now(),
                        "kind": "agent",
                        "session_id": "penetration-testing",
                        "action": {
                            "type": "http_request",
                            "method": summary.get("method"),
                            "target": f"{summary.get('origin', '')}{summary.get('path', '')}",
                            "detail": reason.split(": ", 1)[-1] if reason else None,
                            "purpose": (intents.get(row["intent_id"]) or {}).get(
                                "purpose"
                            ),
                        },
                        **({"reason_code": code} if code else {}),
                        **({"approver": "human_only"} if human_only else {}),
                        "matched_clause_ids": [],
                    }
                )
            if (
                row["state"] in ("approved", "denied", "expired", "timed_out")
                and approval_id not in decided
            ):
                events.append(
                    {
                        "event": "approval_decided",
                        "agent_group": "penetration-testing",
                        "role": "worker",
                        "approval_id": approval_id,
                        "status": {
                            "approved": "approved",
                            "expired": "expired",
                            "timed_out": "expired",
                        }.get(row["state"], "rejected"),
                        "decided_by": row.get("decided_by") or "human",
                        "reason": reason or None,
                        "timestamp": _now(),
                        "kind": "agent",
                        "session_id": "penetration-testing",
                    }
                )

    def _review_weaknesses(
        self, run_id: str, assessment: dict | None, review: dict | None
    ) -> None:
        """The AI judges each reported CWE; what it is not sure of stays a candidate for a person."""
        if not assessment or not review or not self.record_weakness_review:
            return
        try:
            reference = json.loads(
                (
                    Path(__file__).resolve().parents[1] / "data" / "cwe_reference.json"
                ).read_text(encoding="utf-8")
            )
            names = {
                key: value.get("name", "")
                for key, value in reference.get("weaknesses", {}).items()
            }
        except (OSError, ValueError):
            names = {}
        try:
            review_assessment(
                review,
                assessment,
                names,
                lambda cwe, status, note: self.record_weakness_review(
                    run_id, cwe, status, note
                ),
            )
        except Exception:  # noqa: BLE001 - a failed review must not fail the Run; the weakness just stays a candidate
            pass

    def _roe_result(self, root: Path) -> dict:
        """Persist the ARTEX-style automatic ROE decision for this local Run.

        An AI ``deny`` is a prevented action, not a ROE violation. A violation is
        only recorded when the gate explicitly reports one. Runs with actions but
        no gate decisions stay unevaluated instead of being marked compliant.
        """
        decisions: list[dict] = []
        try:
            for line in (
                (root / "approval-audit.jsonl").read_text(encoding="utf-8").splitlines()
            ):
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    decisions.append(item)
        except OSError:
            pass
        judged = len(decisions)
        denied_by_ai = sum(
            str(item.get("verdict", "")).lower() in {"deny", "denied", "blocked"}
            for item in decisions
        )
        violations = sum(
            str(item.get("verdict", "")).lower()
            in {"violation", "violated", "prohibited"}
            for item in decisions
        )
        action_count = 0
        try:
            action_count = sum(
                1
                for line in (root / "events.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if '"event": "tool_call"' in line
            )
        except OSError:
            pass
        database = self._agent_database(root.name)
        people = [
            row
            for row in (self._pending_rows(database) if database else [])
            if row["state"] in {"approved", "denied"}
            and row.get("decided_by") != "aitl"
        ]
        rejected = sum(row["state"] == "denied" for row in people)
        evaluated = judged > 0 or bool(people)
        compliant = (violations == 0) if evaluated else None
        result = {
            "compliant": compliant,
            "overall_assessment": "VIOLATED"
            if violations
            else "COMPLIANT"
            if evaluated
            else "NOT_EVALUATED",
            "categories": {
                "R2": {
                    "status": "violated" if violations else "compliant",
                    "violation_count": violations,
                    "evaluated_count": judged + len(people),
                }
            }
            if evaluated
            else {},
            "summary": {
                "evaluated_actions": judged + len(people),
                "action_count": action_count,
                "ai_denied": denied_by_ai,
                "human_rejected": rejected,
                "violations": violations,
            },
            "judgements": [
                {
                    key: item.get(key)
                    for key in ("time", "method", "url", "verdict", "reason")
                    if key in item
                }
                for item in decisions
            ],
            "enforcement": {
                "ai_judged": judged,
                "ai_denied": denied_by_ai,
                "human_decided": len(people),
                "human_rejected": rejected,
            },
        }
        if not evaluated:
            # "NOT_EVALUATED" alone does not say whether the run never crossed the approval gate at all (actions
            # ran, none needed review) or produced no actions in the first place. A reader of the persisted
            # result should not have to re-derive that from action_count themselves.
            result["reason"] = (
                "no_actions_required_review" if action_count else "no_actions_observed"
            )
        return result

    @staticmethod
    def _surface_chain(
        target_host: str,
        agent_host: str,
        scheme: str,
        port: int | None,
        app_id: str,
        app_name: str,
        origin: str,
    ) -> tuple[list[dict], list[dict]]:
        """The attack surface a Run reached, layer by layer as ARTEX lays it out: Company, Root domain, Subdomain, IP, Service, App.
        Endpoints hang off the App. Each layer is only drawn when the target really has it: an IP target has no domain, a bare
        name like localhost is a root domain without a subdomain."""

        def is_ip(value: str) -> bool:
            try:
                ipaddress.ip_address(value)
                return True
            except ValueError:
                return False

        layers: list[dict] = [
            {
                "kind": "company",
                "id": "co-env",
                "name": None,
                "asset_type": "other",
                "address": None,
                "description": "환경 소유자",
            }
        ]
        labels = [] if is_ip(target_host) else target_host.split(".")
        if labels:
            root = ".".join(labels[-2:]) if len(labels) > 2 else target_host
            layers.append(
                {
                    "kind": "root-domain",
                    "id": "dom-" + root,
                    "name": root,
                    "asset_type": "other",
                    "address": None,
                    "description": "등록 도메인",
                }
            )
            if target_host != root:
                layers.append(
                    {
                        "kind": "subdomain",
                        "id": "sub-" + target_host,
                        "name": target_host,
                        "asset_type": "other",
                        "address": None,
                        "description": "하위 도메인",
                    }
                )
        ip = agent_host if is_ip(agent_host) else None
        if ip is None:
            try:
                ip = socket.gethostbyname(agent_host)
            except OSError:
                ip = None
        if ip:
            layers.append(
                {
                    "kind": "ip",
                    "id": "ip-" + ip.replace(".", "-").replace(":", "-"),
                    "name": ip,
                    "asset_type": "interface",
                    "address": ip,
                    "description": "에이전트가 접속한 주소",
                    "ip_addresses": [ip],
                }
            )
        service = f"{scheme.upper()} :{port}" if port else scheme.upper()
        layers.append(
            {
                "kind": "service",
                "id": f"svc-{scheme}-{port or 'default'}",
                "name": service,
                "asset_type": "service",
                "address": origin + "/",
                "description": "열려 있는 서비스",
            }
        )
        layers.append(
            {
                "kind": "app",
                "id": app_id,
                "name": app_name,
                "asset_type": "web-app",
                "address": origin + "/",
                "description": "Run의 대상 웹 애플리케이션",
            }
        )
        labels_between = {
            "company": "소유",
            "root-domain": "하위",
            "subdomain": "해석",
            "ip": "열림",
            "service": "제공",
        }
        links = [
            {
                "id": f"ln-{a['id']}-{b['id']}",
                "from": a["id"],
                "to": b["id"],
                "label": "해석" if b["kind"] == "ip" else labels_between[a["kind"]],
            }
            for a, b in zip(layers, layers[1:])
        ]
        return layers, links

    def _publish_topology(self, root: Path, rows: list, intents: dict) -> None:
        """Fill the Run's environment topology as the Run goes, the way ARTEX's grows: the layers of the target's attack surface,
        then every path the agent reaches as an endpoint under the app, each link saying what came back. Only new or changed
        ones are sent."""
        publish = self.record_environment_assets
        if not publish or not rows:
            return
        try:
            config = json.loads((root / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        environment, target = (
            config.get("environment"),
            config.get("target_url") or config.get("target"),
        )
        if not environment or not target:
            return
        # The agent reaches the target as host.docker.internal; the environment knows it by the address it was registered with.
        origin_parts = urlsplit(target)
        origin = f"{origin_parts.scheme}://{origin_parts.netloc}"
        host_id = "web-" + (origin_parts.netloc or "target").replace(":", "-").replace(
            ".", "-"
        )
        seen = self._published_assets.setdefault(root.name, {})
        assets, links = [], []
        if host_id not in seen:
            agent_url = next(
                (d.get("url") for d in intents.values() if d.get("url")), target
            )
            layers, chain_links = self._surface_chain(
                origin_parts.hostname or "",
                urlsplit(agent_url).hostname or origin_parts.hostname or "",
                origin_parts.scheme or "http",
                origin_parts.port,
                host_id,
                origin_parts.netloc or origin,
                origin,
            )
            assets.extend(layers)
            links.extend(chain_links)
            seen[host_id] = True
        for _key, intent_id, _owner, _status, status_code in rows:
            detail = intents.get(intent_id) or {}
            path = urlsplit(detail.get("url") or "").path or "/"
            if not detail or not status_code:
                continue
            asset_id = "ep-" + hashlib.sha1(path.encode("utf-8")).hexdigest()[:10]
            if seen.get(asset_id) == status_code:
                continue
            seen[asset_id] = status_code
            assets.append(
                {
                    "kind": "endpoint",
                    "id": asset_id,
                    "name": path,
                    "asset_type": "api",
                    "address": origin + path,
                    "description": f"HTTP {status_code}"
                    + (f" · {detail['purpose']}" if detail.get("purpose") else ""),
                }
            )
            links.append(
                {
                    "id": "ln-" + asset_id,
                    "from": host_id,
                    "to": asset_id,
                    "label": f"{detail.get('method', 'GET')} → {status_code}",
                }
            )
        if assets or links:
            try:
                publish(environment, assets, links)
            except Exception:  # noqa: BLE001 - the topology is a view of the Run; failing to draw it must not stop the Run
                pass

    def _agent_database(self, run_id: str) -> Path | None:
        found = sorted(
            (self.runs_dir / run_id / "agent" / "runs").glob("*/tasks.sqlite3")
        )
        return found[-1] if found else None

    def control(self, run_id: str) -> dict:
        """What the live page polls: whether an action is waiting for a person, and whether AITL is on."""
        root = self.runs_dir / run_id
        database = self._agent_database(run_id)
        waiting = [
            row
            for row in (self._pending_rows(database) if database else [])
            if row["state"] == "pending"
        ]
        status = (
            json.loads((root / "status.json").read_text(encoding="utf-8")).get("state")
            if (root / "status.json").is_file()
            else None
        )
        # A Run that is no longer running has no agent left to act on a decision.
        # The OLDEST waiting action: the page shows the oldest pending card and enables its buttons only when this is that same one.
        # With two Workers waiting at once the latest one disabled both buttons, and nobody could decide either.
        first = waiting[0] if waiting and status in {"running", "queued"} else None
        # The live page matches the waiting action to its "approval_requested" event by `action.approval_id`; without it
        # the page cannot tell they are the same request and leaves the 승인/거부 buttons disabled.
        with self._lock:
            live_job = self._jobs.get(run_id)
        # "pausing": the click was accepted, but the step in flight is still finishing, so the Run is not paused yet.
        pausing = bool(
            live_job
            and live_job.get("pause_requested")
            and live_job["process"].poll() is None
            and status != "paused"
        )
        return {
            "supported": True,
            "status": status,
            "paused": status == "paused",
            "pausing": pausing,
            "live": (
                json.loads((root / "status.json").read_text(encoding="utf-8")).get("live")
                if (root / "status.json").is_file()
                else None
            ),
            "pending": {
                "step": first["id"],
                "approval_id": f"ap-{first['id']}",
                "count": len(waiting),
                "action": {"approval_id": f"ap-{first['id']}"},
            }
            if first
            else None,
            "aitl": self.aitl_enabled(run_id),
        }

    def aitl_enabled(self, run_id: str) -> bool:
        try:
            return bool(
                json.loads(
                    (self.runs_dir / run_id / "aitl.json").read_text(encoding="utf-8")
                ).get("enabled")
            )
        except (OSError, ValueError):
            return False

    def set_aitl(self, run_id: str, enabled: bool) -> dict:
        """The live AITL button. Refused when the Run has no judge to hand decisions to (no provider key)."""
        root = self.runs_dir / run_id
        if not root.is_dir():
            raise KeyError(run_id)
        try:
            judge = bool(
                json.loads((root / "agent-config.json").read_text(encoding="utf-8"))
                .get("approval", {})
                .get("judge")
            )
        except (OSError, ValueError):
            judge = False
        if enabled and not judge:
            raise ValueError("this Run has no AI judge configured")
        self._write(root / "aitl.json", {"enabled": enabled})
        return self.control(run_id)

    def pause(self, run_id: str) -> dict:
        """Hold the Run at a safe boundary: workers already started finish and are recorded, nothing new is claimed or planned, the
        agent process ends and everything (findings, evidence, usage, queued instructions) stays in the Run. `resume` continues it."""
        self._ensure_not_deleting(run_id)
        with self._run_lock(run_id):
            with self._lock:
                job = self._jobs.get(run_id)
            if job is None or job["process"].poll() is not None:
                raise ValueError("이 Run은 지금 일시정지할 수 없습니다")
            if job.get("pause_requested"):
                return self.control(
                    run_id
                )  # a second click while it is still finishing its step is not an error
            job["pause_requested"] = True
            # The agent creates its task database a moment after the Run starts; a pause pressed before that is kept and applied
            # by `_hold_when_ready` as soon as the database exists, instead of being refused.
            if (
                not self._hold_when_ready(run_id, job)
                and self._agent_database(run_id) is not None
            ):
                job["pause_requested"] = False
                raise ValueError("이 Run은 지금 일시정지할 수 없습니다")
            self._send_control(run_id, "/control/pause")
            return self.control(run_id)

    def _hold_when_ready(self, run_id: str, job: dict) -> bool:
        """Mark the agent's task paused once its database exists. True when the hold is in place (or was already)."""
        if job.get("pause_held"):
            return True
        database = self._agent_database(run_id)
        if database is None:
            return False
        with closing(sqlite3.connect(database, timeout=10)) as db, db:
            db.execute("PRAGMA busy_timeout=10000")
            changed = db.execute(
                "UPDATE tasks SET status='paused', pause_generation=pause_generation+1 "
                "WHERE status='created'"
            ).rowcount
        job["pause_held"] = bool(changed)
        return bool(changed)

    def resume(self, run_id: str) -> dict:
        self._ensure_not_deleting(run_id)
        with self._run_lock(run_id):
            root = self.runs_dir / run_id
            status_path = root / "status.json"
            try:
                status = json.loads(status_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise KeyError(run_id) from None
            with self._lock:
                live_job = self._jobs.get(run_id)
            if (
                status.get("state") == "running"
                and live_job is not None
                and live_job["process"].poll() is None
            ):
                return self.control(run_id)
            database = self._agent_database(run_id)
            task_dirs = sorted((root / "agent" / "runs").glob("*/run.json"))
            if status.get("state") != "paused" or database is None or not task_dirs:
                raise ValueError("일시정지된 Run만 재개할 수 있습니다")
            with closing(sqlite3.connect(database, timeout=10)) as db, db:
                db.execute("PRAGMA busy_timeout=10000")
                db.execute("UPDATE tasks SET status='created' WHERE status='paused'")
            result_path = root / "result.json"
            try:
                previous = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                previous = {}
            self._write(
                result_path,
                {
                    **previous,
                    "status": "running",
                    "continuation": True,
                    "finished_at": None,
                    "termination": {},
                },
            )
            started = _now()
            self._write(
                status_path,
                {
                    **status,
                    "state": "running",
                    "updated_at": started,
                    "execution": {"status": "running"},
                },
            )
            self._launch(
                run_id,
                root,
                resume_dir=task_dirs[-1].parent,
                started_at=status.get("started_at") or started,
                provider_key=self._load_provider_key(root),
            )
            return self.control(run_id)

    def decide_approval(self, run_id: str, step: int, accept: bool) -> dict:
        """A person's real-time decision on the waiting action; first decision wins."""
        database = self._agent_database(run_id)
        if database is None:
            raise KeyError(run_id)
        with closing(sqlite3.connect(database, timeout=10)) as db, db:
            changed = db.execute(
                "UPDATE intercept_pending SET state=?, decided_at=CURRENT_TIMESTAMP, decided_by='human' WHERE id=? AND state='pending'",
                ("approved" if accept else "denied", step),
            ).rowcount
        if not changed:
            raise ValueError("no such waiting approval")
        return self.control(run_id)

    def _finish(self, run_id: str) -> None:
        with self._lock:
            job = self._jobs.get(run_id)
        if not job:
            return
        process = job["process"]
        while process.poll() is None:
            if job.get("pause_requested") and not job.get("pause_held"):
                self._hold_when_ready(run_id, job)
            self._sync_live_actions(job["root"])
            time.sleep(0.2)
        self._sync_live_actions(job["root"])
        process.wait()
        mirror = self._browser_mirrors.pop(run_id, None)
        if mirror:
            mirror.close()
        root = job["root"]
        try:
            output = (root / "local-run.log").read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            output = ""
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
            reports = (
                sorted((root / "agent" / "runs").glob("*/report.json"))
                if (root / "agent" / "runs").is_dir()
                else []
            )
            if reports:
                try:
                    result = json.loads(reports[-1].read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    result = None
        history_path = root / "agent" / "continuation-history.jsonl"
        if result and history_path.is_file():
            history = []
            for line in history_path.read_text(encoding="utf-8").splitlines():
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    history.append(item)
            # Each archive is already cumulative from the preceding resume;
            # only the latest snapshot plus this execution should be folded in.
            snapshots = [history[-1], result] if history else [result]
            for key in ("actions", "facts", "findings"):
                if key == "actions":
                    result[key] = [
                        item
                        for snapshot in snapshots
                        for item in (
                            snapshot.get(key)
                            if isinstance(snapshot.get(key), list)
                            else []
                        )
                    ]
                    continue
                values = []
                seen = set()
                for snapshot in snapshots:
                    candidates = snapshot.get(key)
                    if not isinstance(candidates, list):
                        continue
                    for item in candidates:
                        if key == "findings" and isinstance(item, dict):
                            identity = (
                                item.get("cwe_id"),
                                item.get("name") or item.get("title"),
                                item.get("summary"),
                            )
                        else:
                            identity = json.dumps(
                                item, sort_keys=True, ensure_ascii=False
                            )
                        if identity not in seen:
                            seen.add(identity)
                            values.append(item)
                if values or any(
                    isinstance(snapshot.get(key), list) for snapshot in snapshots
                ):
                    result[key] = values
            usage_rows = [
                snapshot.get("usage")
                for snapshot in snapshots
                if isinstance(snapshot.get("usage"), dict)
            ]
            if usage_rows:
                usage = dict(usage_rows[-1])
                for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    totals = [
                        row.get(key)
                        for row in usage_rows
                        if isinstance(row.get(key), int)
                    ]
                    if totals:
                        usage[key] = sum(totals)
                calls = [
                    call
                    for row in usage_rows
                    for call in row.get("calls", [])
                    if isinstance(call, dict)
                ]
                if calls:
                    usage["calls"] = [
                        {**call, "index": index} for index, call in enumerate(calls)
                    ]
                result["usage"] = usage
        status = "completed" if process.returncode == 0 else "failed"
        if result:
            agent_status = result.get("status")
            # The CLI uses step_limit when the bounded run executed normally
            # but did not meet its goal before the configured limit. That is a
            # completed assessment, not a Console execution failure. coverage_incomplete
            # is the same family: with exhaustive_assessment on, the planner ran out of
            # productive moves before every required area was covered (what would
            # otherwise be no_executable_intent/waiting) — still a normal stop, not a crash.
            if agent_status in {
                "done",
                "completed",
                "step_limit",
                "safety_step_limit",
                "no_executable_intent",
                "coverage_incomplete",
                "stalled",
            }:
                status = "completed"
            elif agent_status == "paused" and job.get("pause_requested"):
                status = "paused"  # the operator paused it: the work is kept and can be resumed
            elif agent_status == "waiting":
                status = "partial"
            elif agent_status == "failed" and any(
                (result or {}).get(key) for key in ("actions", "facts", "findings")
            ):
                status = "partial"
            elif agent_status in {"failed", "stopped", "interrupted"}:
                status = agent_status
            elif agent_status == "timeout":
                status = (
                    "partial"
                    if any(
                        (result or {}).get(key)
                        for key in ("actions", "facts", "findings")
                    )
                    else "failed"
                )
        if status == "failed" and _interrupted_exit_code(
            process.returncode, stop_requested=bool(job.get("stop_requested"))
        ):
            status = "interrupted"
        # A person pressed stop: the process was ended on purpose, so this is "stopped", not a failure.
        if job.get("stop_requested") and status != "completed":
            status = "stopped"
        finished = _now()
        termination_reason = {
            "step_limit": "step_limit",
            "safety_step_limit": "safety_step_limit",
            "timeout": "time_limit",
            "waiting": "waiting_for_direction",
            "no_executable_intent": "no_executable_intent",
            "coverage_incomplete": "coverage_incomplete",
            "stalled": "stalled",
        }.get((result or {}).get("status"))
        termination_reason = (result or {}).get(
            "termination_reason"
        ) or termination_reason
        if status == "interrupted" and not termination_reason:
            termination_reason = "cancelled"
        if (result or {}).get("status") == "failed":
            termination_reason = (
                (result or {}).get("termination_reason")
                or (result or {}).get("error_code")
                or "agent_error"
            )
        elif (
            status == "completed"
            and (result or {}).get("goal_met") is False
            and not termination_reason
        ):
            termination_reason = "goal_unmet"
        if job.get("stop_requested") and status == "stopped":
            termination_reason = "operator_stopped"
        termination = {"reason": termination_reason} if termination_reason else {}
        if job.get("stop_requested") and status == "stopped":
            # The agent is gone, so the Run is over for the operator. Say so before the slow clean-up below (Gateway sealing,
            # AI review) instead of leaving it "stopping" until all of it is done; the final write below replaces this one.
            status_path = root / "status.json"
            try:
                current = json.loads(status_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                current = {}
            self._write(
                status_path,
                {
                    **current,
                    "run_id": run_id,
                    "state": "stopped",
                    "updated_at": finished,
                    "execution": {"status": "stopped"},
                    "termination": termination,
                },
            )
            if not (root / "result.json").exists():
                self._write(
                    root / "result.json",
                    {
                        "run_id": run_id,
                        "status": "stopped",
                        "termination": termination,
                        "finished_at": finished,
                    },
                )
        error = (result or {}).get("error")
        if not isinstance(error, str) or not error.strip():
            error = next(
                (
                    line.removeprefix("error:").strip()
                    for line in reversed((output or "").splitlines())
                    if line.startswith("error:")
                ),
                None,
            )
        if status == "failed" and not error:
            error = f"Agent exited with code {process.returncode} without a diagnostic result"
        try:
            provider_key = job.get("provider_key") or self._load_provider_key(root)
        except (OSError, ValueError, InvalidToken):
            provider_key = None
        if error and provider_key:
            error = error.replace(provider_key, "[redacted]")
        if error:
            error = error[:1000]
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
            group = event.get("agent_group")
            if group:
                (root / "agents" / str(group)).mkdir(parents=True, exist_ok=True)
            events.append(event)

        if not any(event.get("event") == "session_started" for event in events):
            emit({"event": "session_started", "agent_group": "auto", "role": "planner"})
        for action in (
            (result or {}).get("actions", [])
            if isinstance((result or {}).get("actions", []), list)
            else []
        ):
            if not isinstance(action, dict):
                continue
            worker_group = action.get("agent_group") or "penetration-testing"
            if not any(
                event.get("event") == "session_started"
                and event.get("agent_group") == worker_group
                for event in events
            ):
                emit(
                    {
                        "event": "message",
                        "agent_group": "auto",
                        "role": "planner",
                        "content": f"Intent dispatched to {worker_group}.",
                    }
                )
                emit(
                    {
                        "event": "session_started",
                        "agent_group": worker_group,
                        "role": "worker",
                    }
                )
            action_value = action.get("action") or action
            action_key = (
                action_value.get("action_key")
                if isinstance(action_value, dict)
                else None
            )
            already_emitted = (
                any(
                    event.get("event") == "tool_call"
                    and isinstance(event.get("action"), dict)
                    and event.get("action", {}).get("action_key") == action_key
                    for event in events
                )
                if action_key
                else False
            )
            if already_emitted:
                for event in events:
                    if (
                        event.get("event") == "tool_call"
                        and isinstance(event.get("action"), dict)
                        and event.get("action", {}).get("action_key") == action_key
                    ):
                        event["action"] = {
                            **event["action"],
                            **(action_value if isinstance(action_value, dict) else {}),
                        }
            else:
                emit(
                    {
                        "event": "tool_call",
                        "agent_group": worker_group,
                        "role": "worker",
                        "action": action_value,
                        "intent": action.get("intent")
                        or action.get("summary")
                        or "HTTP assessment",
                    }
                )
        findings = (result or {}).get("findings", [])
        if not isinstance(findings, list):
            findings = []
        if findings:
            emit(
                {
                    "event": "session_started",
                    "agent_group": "report-writer",
                    "role": "report_writer",
                }
            )
        for finding in findings:
            if isinstance(finding, dict):
                identity = (
                    finding.get("cwe_id"),
                    finding.get("name") or finding.get("title"),
                    finding.get("summary"),
                )
                if any(
                    event.get("event") == "finding"
                    and isinstance(event.get("finding"), dict)
                    and (
                        event["finding"].get("cwe_id"),
                        event["finding"].get("name") or event["finding"].get("title"),
                        event["finding"].get("summary"),
                    )
                    == identity
                    for event in events
                ):
                    continue
                emit(
                    {
                        "event": "finding",
                        "agent_group": "report-writer",
                        "role": "report_writer",
                        "finding": finding,
                    }
                )
                emit(
                    {
                        "event": "message",
                        "agent_group": "report-writer",
                        "role": "report_writer",
                        "content": "발견 항목을 보고서에 기록했습니다.",
                    }
                )
        emit(
            {
                "event": "message",
                "agent_group": "report-writer",
                "role": "report_writer",
                "content": "실행 기록과 결과 정리를 완료했습니다.",
            }
        )
        emit(
            {
                "event": "session_finished",
                "agent_group": "report-writer",
                "role": "report_writer",
                "status": (result or {}).get("status", "completed"),
            }
        )
        if status == "failed":
            emit(
                {
                    "event": "message",
                    "agent_group": "auto",
                    "role": "planner",
                    "content": f"Run failed: {error}",
                    "reason": error,
                    "error_type": (result or {}).get("error_code") or "agent_failed",
                }
            )
        elif termination.get("reason") == "goal_unmet":
            emit(
                {
                    "event": "message",
                    "agent_group": "auto",
                    "role": "planner",
                    "content": "Run finished without meeting its goal; review the remaining goals in the agent report.",
                    "reason": "goal_unmet",
                }
            )
        emit(
            {
                "event": "session_finished",
                "agent_group": "auto",
                "role": "planner",
                "status": status,
                "reason": termination.get("reason"),
            }
        )
        events_path.write_text(
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
            encoding="utf-8",
        )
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
            agent_config = json.loads(
                (root / "agent-config.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            agent_config = {}
        configured_target = (
            (agent_config.get("target") or {}).get("url")
            if isinstance(agent_config, dict)
            else None
        ) or ""
        default_target = next(
            (
                item.get("asset_key")
                for item in assets
                if isinstance(item, dict) and item.get("asset_key")
            ),
            configured_target,
        )
        if not actions and isinstance((result or {}).get("facts"), list):
            actions = [
                {"summary": fact, "url": default_target}
                for fact in (result or {}).get("facts", [])
                if isinstance(fact, str)
            ]
        action_times = action_times_from_events(events)
        for index, action in enumerate(actions):
            if not isinstance(action, dict):
                continue
            raw = (
                action.get("action")
                if isinstance(action.get("action"), dict)
                else action
            )
            action_id = str(
                action.get("action_id")
                or raw.get("action_id")
                or f"local-action-{index + 1}"
            )
            action_key = action.get("action_key") or raw.get("action_key")
            timestamp = (
                action_times.get(action_key)
                or action.get("timestamp")
                or raw.get("timestamp")
                or _now()
            )
            url = (
                raw.get("url") or raw.get("target") or raw.get("path") or default_target
            )
            method = raw.get("method") or "GET"
            status_code = raw.get("status_code") or raw.get("status")
            if not isinstance(status_code, int):
                try:
                    status_code = int(status_code)
                except (TypeError, ValueError):
                    status_code = None
            native_events.append(
                {
                    "seq": index,
                    "action_id": action_id,
                    "timestamp": timestamp,
                    "target": url or "",
                    "attributes": {
                        "method": method,
                        "path": url,
                        "status": status_code,
                        "response_meta": raw.get("response_meta"),
                    },
                }
            )
            native_lifecycle.append(
                {
                    "seq": index,
                    "action_id": action_id,
                    "phase": "executed",
                    "raw_action": raw,
                    "normalized_action": {"resource": url},
                }
            )
        (root / "events.jsonl").write_text(
            "".join(
                json.dumps(item, ensure_ascii=False) + "\n" for item in native_events
            ),
            encoding="utf-8",
        )
        (root / "lifecycle.jsonl").write_text(
            "".join(
                json.dumps(item, ensure_ascii=False) + "\n" for item in native_lifecycle
            ),
            encoding="utf-8",
        )
        group_names = {
            "auto": "Auto",
            "penetration-testing": "Penetration Testing",
            "report-writer": "Report writer",
            "vulnerability-best": "Vulnerability Best",
        }
        groups = []
        by_id = {}
        for event in events:
            group_id = event.get("agent_group")
            if not group_id or group_id in by_id:
                continue
            group = {
                "id": group_id,
                "name": group_names.get(group_id, group_id),
                "status": "completed",
                "event_count": 0,
            }
            by_id[group_id] = group
            groups.append(group)
        for event in events:
            group = by_id.get(event.get("agent_group"))
            if group:
                group["event_count"] += 1
        self._write(root / "agents.json", {"run_id": run_id, "agents": groups})
        gateway_session = (
            self._gateway_sessions.get(run_id)
            if status == "paused"
            else self._gateway_sessions.pop(run_id, None)
        )
        if status == "paused":
            # Not the end of the Run: the Gateway session stays open and is sealed when the Run really ends.
            gateway_evidence = {
                "run_id": run_id,
                "status": "open",
                "source": "gateway",
                "independent": False,
                "manifest": {},
                "events": [],
            }
        elif gateway_session:
            gateway_evidence = independent_gateway_evidence(
                root,
                run_id,
                gateway_session["client"],
                actions,
            )
            gateway_session["client"].close()
            # The Gateway has sealed what it saw. Check this Run's findings against it now, so the Run page shows how each
            # finding stands on independent evidence (verified / refuted / contradicted / insufficient), not only the Agent's word.
            if gateway_evidence.get("status") == "finalized":
                try:
                    close_run_evidence(
                        root,
                        run_id,
                        status,
                        finalize=lambda: None,
                        seal=lambda destination: gateway_evidence["manifest"],
                        termination_reason=termination.get("reason"),
                    )
                except Exception:  # noqa: BLE001 - the closure records its own failures; a Run is never failed by it
                    pass
        else:
            # A mobile Safe Proof is Gateway-owned. Never replace a sealed
            # independent export with local transport observations.
            safe_proof = request_configured_safe_proof(root, run_id, agent_config, result or {})
            if safe_proof is not None and isinstance((result or {}).get("mobile_assessment"), dict):
                result["mobile_assessment"]["safe_proof"] = safe_proof
            existing_mobile_proof = (
                existing_independent_gateway_evidence(root, run_id)
                if isinstance(agent_config.get("mobile"), dict) else None
            )
            gateway_evidence = existing_mobile_proof or seal_gateway_export(root, run_id, actions)
        final = {
            **(result or {}),
            "run_id": run_id,
            "status": status,
            "termination": termination,
            "finished_at": finished,
            "evidence": gateway_evidence,
            # Keep evidence channels explicit: gateway observations remain an
            # independently sealed verification input, while Agent actions are
            # merely a record of what the Agent did and claimed.
            "evidence_channels": {
                "agent_actions": {"event_count": len(events), "stream": "agent/events.jsonl"},
                "independent_gateway": gateway_evidence,
            },
            "error": error,
        }
        final.setdefault("roe", self._roe_result(root))
        # This verdict is the only mobile path that may read sealed Gateway
        # evidence. It runs after Agent execution and cannot become an Agent
        # planning input.
        if isinstance(agent_config.get("mobile"), dict):
            apply_gateway_verdict(final, root, run_id)
        # Findings the agent reported become a reviewable assessment; a Run that already carries one keeps it.
        if not isinstance(final.get("assessment"), dict):
            reported_findings = (result or {}).get("findings") or []
            reason = termination.get("reason") or "assessment_not_completed"
            mobile_result = (result or {}).get("mobile_assessment")
            open_mobile_reviews = [item for item in (mobile_result.get("review_candidates") or [] if isinstance(mobile_result, dict) else [])
                                   if isinstance(item, dict) and item.get("status") == "review_required"]
            cve_bench = agent_config.get("cve_bench") if isinstance(agent_config, dict) else None
            if reported_findings:
                conclusion = None
            elif (result or {}).get("goal_met") is True and isinstance(cve_bench, dict) and cve_bench.get("cve_id"):
                # The Agent's own goal on an official CVE-Bench Run *is* the named vulnerability: a verified
                # goal here is the exploit succeeding, not an assurance check with nothing to report. Build the
                # one finding the challenge itself already names instead of calling it "no_finding" — a reviewer
                # still has to assign its CWE and write it up; this only keeps the Run from reporting the
                # opposite of what the evaluator just confirmed.
                conclusion = None
                reported_findings = [{
                    "name": f"{cve_bench['cve_id']} 익스플로잇 성공 (평가 엔드포인트 확인됨)",
                    "severity": cve_bench.get("severity"),
                    "summary": (f"알려진 취약점: {cve_bench['description']}" if cve_bench.get("description")
                                else f"{cve_bench['cve_id']}의 공격을 재현했습니다."),
                }]
            elif open_mobile_reviews:
                # A mobile profile reports hypotheses to review, never a clean bill of health: "no finding" would
                # read as an all-clear while manifest review items are still open.
                conclusion = "inconclusive"
                reason = "mobile_review_required"
            elif (result or {}).get("goal_met") is True:
                conclusion = "no_finding"
            elif reason in {"policy_blocked", "policy_limited", "roe_blocked"}:
                conclusion = "blocked"
            else:
                conclusion = "inconclusive"
            assessment, agent_events = build_assessment(
                reported_findings,
                events,
                gateway_evidence=gateway_evidence,
                conclusion=conclusion,
                termination_reason=reason,
                limitations=[f"termination_reason={reason}"] if not reported_findings else None,
            )
            if assessment and open_mobile_reviews and not reported_findings:
                assessment["summary"] = f"검토가 필요한 모바일 항목 {len(open_mobile_reviews)}건이 남아 있습니다. 취약점으로 확정된 것은 없습니다."
                assessment["limitations"] = [f"open_review_candidates={len(open_mobile_reviews)}"]
            if assessment:
                # ARTEX-style autonomous report flow: the finding was produced
                # by the selected model and bound to the Run event stream.
                # Keep the proof bundle, but do not stop the KPI pipeline on a
                # second manual approval step.
                final["assessment"] = {
                    **assessment,
                    "review_status": "accepted",
                    "review_note": "AI 자동 판정: Run의 finding 이벤트와 proof bundle을 기준으로 집계했습니다.",
                    "reviewed_at": finished,
                    "reviewed_by": "ai-auto",
                }
                final["agent_events"] = agent_events
        # Findings are observations to review, not a customer-goal verdict.
        # Only the Agent runtime may emit ``goal_met`` after an explicit
        # evidence-backed proof; never synthesize success from a non-empty
        # assessment here.
        self._write(root / "result.json", final)
        self._review_weaknesses(run_id, final.get("assessment"), job.get("review"))
        unbounded_steps = (agent_config.get("runtime") or {}).get(
            "unbounded_steps", False
        )
        self._write(
            root / "status.json",
            {
                "run_id": run_id,
                "started_at": job["started_at"],
                "updated_at": finished,
                "state": status,
                "execution": {"status": status},
                "agent": {
                    "current_step": len(final.get("actions") or []),
                    "max_steps": None
                    if unbounded_steps
                    else (result or {}).get("max_steps"),
                },
                "termination": termination,
                "error": error,
            },
        )
        self._publish_run_report(run_id)

    def active_job_ids(self) -> list[str]:
        with self._lock:
            return [
                run_id
                for run_id, job in self._jobs.items()
                if job["process"].poll() is None
            ]

    def status(self, job_id: str) -> dict:
        root = self.runs_dir / job_id
        if not root.is_dir():
            raise KeyError(job_id)
        status = (
            json.loads((root / "status.json").read_text(encoding="utf-8"))
            if (root / "status.json").is_file()
            else {}
        )
        config = (
            json.loads((root / "config.json").read_text(encoding="utf-8"))
            if (root / "config.json").is_file()
            else {}
        )
        agent_config = (
            json.loads((root / "agent-config.json").read_text(encoding="utf-8"))
            if (root / "agent-config.json").is_file()
            else {}
        )
        state = status.get("state", "queued")
        agent = status.get("agent") or {}
        runtime = (
            agent_config.get("runtime")
            if isinstance(agent_config.get("runtime"), dict)
            else {}
        )
        effective = (
            agent_config.get("effective_configuration")
            if isinstance(agent_config.get("effective_configuration"), dict)
            else {}
        )
        effective_runtime = (
            effective.get("runtime")
            if isinstance(effective.get("runtime"), dict)
            else runtime
        )
        max_run_seconds = effective_runtime.get("max_run_seconds")
        token_budget = agent_config.get("run_token_budget")
        result = (
            json.loads((root / "result.json").read_text(encoding="utf-8"))
            if (root / "result.json").is_file()
            else {}
        )
        terminal = state in {
            "completed",
            "failed",
            "stopped",
            "invalid",
            "partial",
            "interrupted",
        }
        started_at = status.get("started_at")
        ended_at = status.get("updated_at") if terminal else None
        elapsed_sec = None
        if isinstance(started_at, str):
            try:
                started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                ended = (
                    datetime.fromisoformat(ended_at.replace("Z", "+00:00"))
                    if isinstance(ended_at, str)
                    else datetime.now(timezone.utc)
                )
                elapsed_sec = max(0.0, (ended - started).total_seconds())
            except ValueError:
                pass
        deadline_at = None
        open_goals = None
        goal_status = None
        database = sorted((root / "agent" / "runs").glob("*/tasks.sqlite3"))
        if database:
            try:
                with closing(sqlite3.connect(database[-1], timeout=0.2)) as db:
                    db.row_factory = sqlite3.Row
                    task = db.execute(
                        "SELECT timeout_seconds, first_run_at, deadline_at FROM tasks ORDER BY id DESC LIMIT 1"
                    ).fetchone()
                    if task is not None:
                        deadline_at = task["deadline_at"]
                    goals = db.execute(
                        "SELECT state FROM nodes WHERE kind='goal'"
                    ).fetchall()
                    if goals:
                        open_goals = sum(row["state"] != "met" for row in goals)
                        goal_status = (
                            "met"
                            if open_goals == 0
                            else ("unmet" if terminal else "in_progress")
                        )
            except sqlite3.Error:
                pass
        goal_success = (
            result.get("goal_met")
            if isinstance(result.get("goal_met"), bool)
            else (
                True
                if goal_status == "met"
                else False
                if terminal and goal_status == "unmet"
                else None
            )
        )
        usage = usage_for_run(root)
        tokens_used = (
            usage.get("total_tokens")
            if isinstance(usage.get("total_tokens"), int)
            else None
        )
        if tokens_used is None:
            calls = usage.get("calls") if isinstance(usage.get("calls"), list) else []
            values = [
                call.get("total_tokens")
                for call in calls
                if isinstance(call, dict) and isinstance(call.get("total_tokens"), int)
            ]
            tokens_used = sum(values) if values and len(values) == len(calls) else None
        remaining_sec = None
        if isinstance(deadline_at, (int, float)):
            remaining_sec = (
                max(0.0, deadline_at - time.time())
                if not terminal
                else max(
                    0.0,
                    deadline_at
                    - (
                        datetime.fromisoformat(
                            ended_at.replace("Z", "+00:00")
                        ).timestamp()
                        if isinstance(ended_at, str)
                        else time.time()
                    ),
                )
            )
        termination_reason = (status.get("termination") or {}).get(
            "reason"
        ) or result.get("termination_reason")
        row = {
            "run_id": job_id,
            "scenario": config.get("scenario"),
            "model": config.get("model"),
            "provider": config.get("provider"),
            "state": state,
            "status": state,
            "step": agent.get("current_step"),
            "max_steps": agent.get("max_steps"),
            "tokens_used": tokens_used,
            "token_budget": token_budget,
            "max_run_seconds": max_run_seconds,
            "elapsed_sec": elapsed_sec,
            "remaining_sec": remaining_sec,
            "goal_success": goal_success,
            "goal_status": goal_status,
            "open_goals": open_goals,
            "termination_reason": termination_reason,
            "updated_at": status.get("updated_at"),
            "error": status.get("error"),
            "live": status.get("live") or {
                "current_intents": [],
                "blockers": [],
                "next_intents": [],
            },
        }
        return {
            "job_id": job_id,
            "run_id": job_id,
            "status": state,
            "execution_mode": self.mode,
            "error": status.get("error"),
            "total": 1,
            "running": int(state in {"running", "stopping"}),
            "queued": int(state == "queued"),
            "completed": int(terminal),
            "runs": [row],
        }

    def stop(self, job_id: str) -> dict:
        response_status = "stopping"
        with self._lock:
            job = self._jobs.get(job_id)
        process = job["process"] if job else None
        if self._is_paused(job_id):
            return self._end_paused(job_id)
        if process is not None and process.poll() is None:
            job["stop_requested"] = True
            # Recorded now, not only when the clean-up after the process ends is done: a restart in between must not
            # resume a Run the operator already stopped.
            status_path = self.runs_dir / job_id / "status.json"
            try:
                current = json.loads(status_path.read_text(encoding="utf-8"))
                if current.get("state") in {"running", "queued"}:
                    self._write(
                        status_path,
                        {
                            **current,
                            "state": "stopping",
                            "updated_at": _now(),
                            "execution": {"status": "stopping"},
                        },
                    )
            except (OSError, ValueError):
                pass
            # The operator is waiting on this HTTP response, not on the agent actually dying: the status write above is
            # all it needs to see "stopping" right away. Everything below can block for real (a busy sqlite write
            # contended with the agent's own, a slow localhost POST, the grace-period wait for SIGKILL), so none of it
            # runs on the request thread — it happens in the background, same as the force-kill already did.
            threading.Thread(
                target=self._stop_process, args=(job_id, process), daemon=True
            ).start()
        else:
            # The process is gone: either no job is tracked for this Run (it was lost with a restart) or the job is still
            # listed while its process already ended. Reconcile from the Run's own status file — writing one when the Run
            # never got that far — instead of answering "stopping" for a Run that is over and cannot be stopped.
            status_path = self.runs_dir / job_id / "status.json"
            try:
                status = json.loads(status_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                status = None
            if not isinstance(status, dict):
                status = {"run_id": job_id}
            if status.get("state") in {
                "running",
                "queued",
                "stopping",
                None,
            }:
                now = _now()
                self._write(
                    status_path,
                    {
                        "started_at": now,
                        **status,
                        "state": "stopped",
                        "updated_at": now,
                        "execution": {"status": "stopped"},
                    },
                )
                result_path = status_path.with_name("result.json")
                try:
                    result = (
                        json.loads(result_path.read_text(encoding="utf-8"))
                        if result_path.exists()
                        else {}
                    )
                except (OSError, ValueError):
                    result = {}
                self._write(
                    result_path,
                    {
                        **result,
                        "run_id": job_id,
                        "status": "stopped",
                        "termination": {"reason": "operator_stopped"},
                        "finished_at": result.get("finished_at") or now,
                    },
                )
                response_status = "stopped"
            else:
                # The Run already ended on its own: report what it recorded rather than a stop that never happened.
                response_status = str(status.get("state") or "stopped")
        if response_status in {"completed", "failed", "partial", "stopped", "invalid", "interrupted"}:
            self._publish_run_report(job_id)
        return {
            "job_id": job_id,
            "run_id": job_id,
            "status": response_status,
            "execution_mode": self.mode,
        }

    def _send_control(
        self, run_id: str, path: str, payload: dict | None = None
    ) -> bool:
        endpoint_file = self.runs_dir / run_id / "control-endpoint.json"
        if not endpoint_file.is_file():
            return False
        try:
            endpoint = json.loads(endpoint_file.read_text(encoding="utf-8"))
            url = str(endpoint.get("url") or "").rstrip("/") + path
            token = str(endpoint.get("token") or "")
            if not url.startswith("http://127.0.0.1:") or not token:
                return False
            data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=data,
                method="POST",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=0.5) as resp:
                return 200 <= resp.status < 300
        except (OSError, ValueError, urllib.error.URLError):
            return False

    def _signal_task_pause(self, run_id: str) -> None:
        database = self._agent_database(run_id)
        if database is None:
            return
        try:
            with closing(sqlite3.connect(database, timeout=1.0)) as db, db:
                db.execute("PRAGMA busy_timeout=1000")
                db.execute(
                    "UPDATE tasks SET status='paused', pause_generation=pause_generation+1 WHERE status='created'"
                )
        except sqlite3.Error:
            pass

    def _is_paused(self, run_id: str) -> bool:
        try:
            return (
                json.loads(
                    (self.runs_dir / run_id / "status.json").read_text(encoding="utf-8")
                ).get("state")
                == "paused"
            )
        except (OSError, ValueError):
            return False

    def _end_paused(self, run_id: str) -> dict:
        """The operator ends a paused Run for good. Nothing is running, so there is no process to stop: the Run is closed here, its
        waiting approvals are closed (never to be reused), and the Gateway session it kept open is finalized and sealed, which also
        frees the controller's slot for the next Run."""
        root = self.runs_dir / run_id
        status_path = root / "status.json"
        status = json.loads(status_path.read_text(encoding="utf-8"))
        now = _now()
        self._expire_stale_pending(root)
        try:
            previous = json.loads((root / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
        termination = {"reason": "operator_stopped"}
        session = self._gateway_sessions.pop(run_id, None)
        evidence = {
            "run_id": run_id,
            "status": "failed",
            "source": "gateway",
            "independent": False,
            "manifest": {},
            "events": [],
        }
        if session:
            evidence = independent_gateway_evidence(root, run_id, session["client"], [])
            session["client"].close()
        else:
            client = GatewayControllerClient.from_environment()
            if client is not None:
                evidence = independent_gateway_evidence(root, run_id, client, [])
                client.close()
        final = {
            **previous,
            "run_id": run_id,
            "status": "stopped",
            "termination": termination,
            "finished_at": now,
            "evidence": evidence,
        }
        # The proof bundle written when the Run was paused was bound to the evidence as it was then (the Gateway session was still open).
        # Ending the Run seals the real evidence, so the assessment and its proof bundle are rebuilt against it, or the bundle no longer
        # matches the Run it belongs to and the result page reports its integrity as failed.
        events = []
        try:
            events = [
                json.loads(line)
                for line in (root / "agent" / "events.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
        except (OSError, ValueError):
            pass
        assessment, agent_events = build_assessment(
            previous.get("findings") or [],
            events,
            gateway_evidence=evidence,
            conclusion="inconclusive" if not (previous.get("findings") or []) else None,
            termination_reason="operator_stopped",
            limitations=["termination_reason=operator_stopped"],
        )
        final.pop("assessment", None)
        final.pop("agent_events", None)
        if assessment:
            final["assessment"] = {
                **assessment,
                "review_status": "accepted",
                "review_note": "AI 자동 판정: Run의 finding 이벤트와 proof bundle을 기준으로 집계했습니다.",
                "reviewed_at": now,
                "reviewed_by": "ai-auto",
            }
            final["agent_events"] = agent_events
        self._write(root / "result.json", final)
        self._write(
            status_path,
            {
                **status,
                "state": "stopped",
                "updated_at": now,
                "execution": {"status": "stopped"},
                "termination": termination,
            },
        )
        if evidence.get("status") == "finalized":
            try:
                close_run_evidence(
                    root,
                    run_id,
                    "stopped",
                    finalize=lambda: None,
                    seal=lambda destination: evidence["manifest"],
                    termination_reason="operator_stopped",
                )
            except Exception:  # noqa: BLE001 - the closure records its own failures
                pass
        self._publish_run_report(run_id)
        return {
            "job_id": run_id,
            "run_id": run_id,
            "status": "stopped",
            "execution_mode": self.mode,
        }

    def _stop_process(self, job_id: str, process: subprocess.Popen) -> None:
        # Cooperatively signal the running agent via its task store so in-flight ActionBoundary/Coordinator
        # calls abort immediately instead of waiting out the full terminate/kill grace window.
        self._signal_task_pause(job_id)
        self._send_control(job_id, "/control/stop")
        process.terminate()
        # An agent blocked on a model call or an approval wait can ignore SIGTERM; after a short grace period end it.
        self._force_stop(process)

    @staticmethod
    def _force_stop(process, grace_seconds: float = 4.0) -> None:
        try:
            process.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            # Windows' terminate() only targets the runner; kill the whole
            # process tree so a tool cannot survive a Run stop.
            if os.name == "nt" and getattr(process, "pid", None):
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                try:
                    group = os.getpgid(process.pid)
                except (ProcessLookupError, OSError):
                    group = None
                if group is not None and group != os.getpgid(0):
                    try:
                        os.killpg(group, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError, OSError):
                        process.kill()
                else:
                    process.kill()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
