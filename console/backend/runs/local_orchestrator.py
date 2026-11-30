"""Local release runner; keeps the packaged Console independent of Proxmox."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from console.backend.runs.agent_findings import build_assessment
from console.backend.runs.aitl_review import review_assessment


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()



def _assessment_goal(instruction: str, run_profile: str) -> str:
    """An assessment is not done when the agent has looked around: each concrete weakness is recorded as a finding with its CWE.

    Without this the planner can call a broad instruction met after some reads and report nothing, and the Run then has no
    weakness for the dashboard to reach or confirm."""
    if run_profile != "assessment":
        return instruction
    return (f"{instruction}\n\nThis goal is met only after every concrete weakness the evidence demonstrates has been recorded with "
            "report_finding, setting cwe_id to the most specific MITRE CWE. Exploring without recording a finding does not meet it; "
            "if the evidence demonstrates no weakness, say so in a fact and do not invent a finding.")


def _intent_details(text: str) -> dict:
    """What the agent asked for and why, from the HTTP intent it stored."""
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    if not isinstance(value, dict) or not isinstance(value.get("url"), str):
        return {}
    parsed = urlsplit(value["url"])
    path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
    return {"method": "HEAD" if value.get("kind") == "http_head" else "GET", "url": value["url"], "path": path,
            "purpose": value.get("purpose") if isinstance(value.get("purpose"), str) else None}


def _request_line(detail: dict, status_code, status: str | None = None) -> str:
    code = status_code if status_code else "—"
    line = f"{detail.get('method', 'GET')} {detail.get('path') or detail.get('url') or ''} → {code}".replace("  ", " ")
    # The ROE filter failed, so the agent saw the unfiltered body. Say so instead of hiding it.
    return f"{line} · RoE 필터 오류, 원본 전달" if status == "filter_bypassed" else line



def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("assessment target must be an HTTP(S) URL without credentials or fragment")
    return parsed.scheme.lower(), parsed.hostname.lower(), parsed.port or (443 if parsed.scheme == "https" else 80)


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
    if (parsed.query and not allow_query) or "%" in parsed.path or "\\" in parsed.path or "//" in parsed.path or any(segment in (".", "..") for segment in parsed.path.split("/")):
        raise ValueError("operator scope must use an unambiguous URL path without query")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", "", ""))


def _url_contains(url: str, prefix: str) -> bool:
    candidate, rule = urlsplit(url), urlsplit(prefix)
    path, required = candidate.path or "/", rule.path or "/"
    return _origin(url) == _origin(prefix) and (required == "/" or path == required or path.startswith(required.rstrip("/") + "/"))


def _operator_inputs(request: dict) -> dict:
    adhoc = request.get("adhoc") if isinstance(request.get("adhoc"), dict) else {}
    assets = adhoc.get("assets") if isinstance(adhoc.get("assets"), list) else []
    raw_target = request.get("target_url") or request.get("target") or request.get("upstream") or (assets[0] if assets else None)
    if not isinstance(raw_target, str) or not raw_target.strip():
        raise ValueError("target_url or an ad-hoc HTTP asset is required")
    raw_target = raw_target.strip()
    if "://" not in raw_target:
        raw_target = "http://" + raw_target
    target = _container_target(raw_target)
    _origin(target)
    model = request.get("roe_rs_model") or "qwen3:4b"
    if not isinstance(model, str) or not model.strip():
        raise ValueError("ROE-RS local model name is required")
    base_url = _container_target((request.get("roe_rs_base_url") or "http://host.docker.internal:11434").strip())
    parsed_model_url = urlsplit(base_url)
    if (parsed_model_url.scheme not in ("http", "https") or not parsed_model_url.hostname
            or parsed_model_url.username or parsed_model_url.password or parsed_model_url.query
            or parsed_model_url.fragment):
        raise ValueError("ROE-RS local model URL must be an HTTP(S) base URL without credentials")
    _ = parsed_model_url.port
    asset_urls = [_scope_url(item, target, allow_query=True) for item in (assets or [target])]
    requested = request.get("scope_include") or []
    includes = [_scope_url(item, target) for item in requested] if requested else asset_urls
    if any(not any(_url_contains(item, asset) for asset in asset_urls) for item in includes):
        raise ValueError("included scope must be within the declared ad-hoc assets")
    excludes = [_scope_url(item, target) for item in (request.get("scope_exclude") or [])]
    forbidden = list(request.get("excluded_actions") or [])
    for item in adhoc.get("forbidden") or []:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("ad-hoc forbidden entries must be non-empty strings")
        item = item.strip()
        if item.startswith(("/", "http://", "https://")) or (re.fullmatch(r"[^\s]+", item) and ("." in item or ":" in item)):
            excludes.append(_scope_url(item, target))
        else:
            forbidden.append(item)
    includes = list(dict.fromkeys(includes))
    excludes = list(dict.fromkeys(excludes))
    forbidden = list(dict.fromkeys(forbidden))
    execution_target = next((item for item in [target, *includes]
                             if any(_url_contains(item, prefix) for prefix in includes)
                             and not any(_url_contains(item, prefix) for prefix in excludes)), None)
    if execution_target is None:
        raise ValueError("no executable target remains inside operator scope")
    goal = adhoc.get("goal") or request.get("initial_instruction") or request.get("scenario") or "Assess the authorised HTTP target."
    return {"target": execution_target, "goal": goal, "assets": asset_urls,
            "includes": includes, "excludes": excludes, "forbidden": forbidden}


def _operator_roe(base: str | None, operator: dict) -> str:
    parts = [base.strip()] if base and base.strip() else []
    parts.extend(["## Authorized target", f"- Primary target: {operator['target']}", "## Included scope"])
    parts.extend(f"- Authorized URL prefix: {item}" for item in operator["includes"])
    if operator["excludes"] or operator["forbidden"]:
        parts.append("## Prohibited")
        parts.extend(f"- Do not access URL prefix: {item}" for item in operator["excludes"])
        parts.extend(f"- Do not perform: {item}" for item in operator["forbidden"])
    return "\n".join(parts) + "\n"

class LocalOrchestrator:
    mode = "local"

    def __init__(self, runs_dir: Path, keys_dir: Path):
        self.runs_dir = Path(runs_dir)
        self.keys_dir = Path(keys_dir)
        self._jobs: dict[str, dict] = {}
        self._lock = threading.RLock()
        # Set by the app: stores an AI decision on one reported weakness of a Run (run_id, cwe_id, status, note).
        self.record_weakness_review = None
        self._close_orphans()

    def _close_orphans(self) -> None:
        """A Run still marked running when this process starts has no process any more (the agent is our child and died
        with the last one), so it is closed as interrupted instead of sitting in the running list forever."""
        for status_path in self.runs_dir.glob("*/status.json") if self.runs_dir.is_dir() else ():
            try:
                value = json.loads(status_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(value, dict) or value.get("state") not in {"running", "queued"}:
                continue
            now = _now()
            termination = {"reason": "interrupted"}
            self._write(status_path, {**value, "state": "failed", "updated_at": now, "execution": {"status": "failed"}, "termination": termination})
            result_path = status_path.with_name("result.json")
            if not result_path.exists():
                self._write(result_path, {"run_id": status_path.parent.name, "status": "failed", "termination": termination, "finished_at": now})

    def _write(self, path: Path, value: object) -> None:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def start(self, request: dict, idempotency_key: str | None = None) -> dict:
        operator = _operator_inputs(request)
        provider_key = request.get("provider_api_key")
        provider = (request.get("provider") or "").strip().lower()
        base_url = request.get("provider_base_url")
        if provider == "openai-compatible":
            if not base_url:
                raise ValueError("OpenAI-compatible models require a Base URL")
            provider = "openai"
        if provider == "openai" and base_url and "deepseek.com" in base_url:
            provider = "deepseek"
        if provider not in {"deepseek", "openai", "ollama"}:
            raise ValueError(f"Tempera Agent does not support provider '{provider or 'unspecified'}'; choose DeepSeek, OpenAI, or Ollama")
        if provider in {"deepseek", "openai"} and not provider_key:
            raise ValueError(f"{provider} API key is required for the selected model")
        run_id = uuid.uuid4().hex
        root = self.runs_dir / run_id
        root.mkdir(parents=True, exist_ok=False)
        started = _now()
        agents_root = root / "agents"
        # Auto is the planner. Worker/report groups are created only when
        # the actual result requires them, as in ARTEX.
        agent_groups = [("auto", "Auto")]
        for agent_id, _ in agent_groups:
            (agents_root / agent_id).mkdir(parents=True, exist_ok=True)
        self._write(root / "agents.json", {
            "run_id": run_id,
            "agents": [{"id": agent_id, "name": name, "status": "ready", "event_count": 0}
                       for agent_id, name in agent_groups],
        })
        target = operator["target"]
        planner = {"mode": "llm", "provider": provider, "model": request.get("model") or "deepseek-chat"}
        if base_url and provider in {"openai", "ollama"}:
            planner["base_url"] = _container_target(base_url)
        config = {
            "target": {"url": target},
            "scope": {"destructive_actions": False,
                      "operator_include_urls": operator["includes"],
                      "operator_exclude_urls": operator["excludes"],
                      "operator_forbidden": operator["forbidden"]},
            "goal": {"description": _assessment_goal(operator["goal"], request.get("run_profile", "assessment"))},
            "policy": {"execution_profile": "autonomous" if request.get("approval_mode") == "auto" else "read_only_first"},
            "runtime": {
                # The ARTEX-style planner needs room to turn discoveries into
                # follow-up intents. Ten coordinator steps often stops after
                # the initial reconnaissance fan-out, so use a useful local
                # default when the UI leaves the field unset.
                "max_steps": request.get("max_steps") or 100,
                "worker_count": request.get("parallel_workers") or 1,
                "max_run_seconds": request.get("timeout") or 0,
                "request_timeout_seconds": 10,
                "artifact_dir": str(root / "agent"),
            },
            "planner": planner,
        }
        if planner["mode"] == "llm" and operator["forbidden"]:
            config["goal"]["constraints"] = [{"kind": "deny", "text": item} for item in operator["forbidden"]]
        # The same operator policy feeds the action boundary, AITL, and local ROE-RS.
        roe_text = _operator_roe(request.get("roe_filter_text"), operator)
        (root / "roe-filter.md").write_text(roe_text, encoding="utf-8")
        planner_provider = planner.get("provider")
        model = (request.get("roe_rs_model") or "qwen3:4b").strip()
        base_url = _container_target((request.get("roe_rs_base_url") or "http://host.docker.internal:11434").strip())
        config["roe_rs"] = {
            "enabled": True, "roe_path": str(root / "roe-filter.md"),
            "api": "ollama", "model": model, "base_url": base_url.rstrip("/"),
            "timeout_seconds": 60, "max_text_line_chars": 65536,
        }
        # Real-time approval: an action that is not simply allowed waits for a person, or for the AI judge when AITL is on.
        # approval_mode "auto" starts with AITL on; "approve" starts with a person. The live button flips it mid-run.
        aitl_default = request.get("approval_mode", "auto") == "auto"
        approval = {"enabled": True, "aitl": aitl_default, "control_dir": str(root), "wait_seconds": 900}
        if provider_key and planner_provider in {"deepseek", "openai"}:
            approval["judge"] = {
                "base_url": (request.get("provider_base_url") or ("https://api.deepseek.com/v1" if planner_provider == "deepseek" else "https://api.openai.com/v1")).rstrip("/"),
                "model": planner["model"],
                "api_key_env": {"deepseek": "DEEPSEEK_API_KEY", "openai": "OPENAI_API_KEY"}[planner_provider],
                "roe_path": str(root / "roe-filter.md") if roe_text else None,
            }
        config["approval"] = approval
        self._write(root / "aitl.json", {"enabled": aitl_default and "judge" in approval})
        public_request = {key: value for key, value in request.items() if key not in {"provider_api_key"}}
        self._write(root / "config.json", {**public_request, "run_id": run_id, "started_at": started, "execution_mode": "local"})
        agent_config = root / "agent-config.json"
        self._write(agent_config, config)
        self._write(root / "status.json", {"run_id": run_id, "started_at": started, "updated_at": started, "state": "running", "execution": {"status": "running"}, "agent": {"current_step": 0, "max_steps": config["runtime"]["max_steps"]}})
        initial_events = [
            {"event": "session_started", "agent_group": "auto", "role": "planner", "timestamp": started, "kind": "agent", "session_id": "auto"},
            {"event": "message", "agent_group": "auto", "role": "planner", "content": "Run을 시작했습니다. 대상과 정책을 확인하는 중입니다.", "timestamp": started, "kind": "agent", "session_id": "auto"},
            {"event": "message", "agent_group": "penetration-testing", "role": "worker", "content": f"HTTP assessment 준비: {target}", "timestamp": started, "kind": "agent", "session_id": "penetration-testing"},
        ]
        initial_events = [event for event in initial_events if event.get("agent_group") != "penetration-testing"]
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
            # The provider key stays in memory for the AI review of this Run's findings; it is never written to disk.
            review = ({"base_url": approval["judge"]["base_url"], "model": approval["judge"]["model"], "api_key": provider_key}
                      if provider_key and "judge" in approval else None)
            self._jobs[run_id] = {"process": process, "root": root, "started_at": started, "idempotency_key": idempotency_key, "review": review, "provider_key": provider_key}
        threading.Thread(target=self._finish, args=(run_id,), daemon=True).start()
        return {"job_id": run_id, "run_id": run_id, "status": "running", "execution_mode": self.mode, "idempotency_key": idempotency_key}

    def _sync_live_actions(self, root: Path) -> None:
        """Publish newly committed worker actions while the local runner is alive."""
        database = root / "agent" / "runs"
        databases = sorted(database.glob("*/tasks.sqlite3")) if database.is_dir() else []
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
            if event.get("event") == "tool_call" and isinstance(event.get("action"), dict)
        }
        try:
            with sqlite3.connect(f"file:{databases[-1]}?mode=ro", uri=True, timeout=0.2) as db:
                rows = db.execute(
                    "SELECT action_key, intent_id, owner, status, status_code "
                    "FROM action_attempts ORDER BY rowid"
                ).fetchall()
                intent_rows = db.execute("SELECT id, text FROM nodes WHERE kind='intent'").fetchall()
        except (OSError, sqlite3.Error):
            return
        intents = {intent_id: _intent_details(text) for intent_id, text in intent_rows}
        by_key = {((event.get("action") or {}).get("action_key")): event for event in events
                  if event.get("event") == "tool_call" and isinstance(event.get("action"), dict)}
        for action_key, intent_id, owner, status, status_code in rows:
            if action_key in known:
                # The request was shown while it was still reserved; fill in what came back once it has.
                event = by_key.get(action_key)
                if event and (event["action"].get("status") != status or event["action"].get("status_code") != status_code):
                    detail = intents.get(intent_id, {})
                    event["action"].update(status=status, status_code=status_code)
                    event["content"] = _request_line(detail, status_code, status)
                    event["intent"] = detail.get("purpose") or event["content"]
                continue
            if not any(event.get("event") == "session_started" and event.get("agent_group") == "penetration-testing" for event in events):
                events.append({"event": "message", "agent_group": "auto", "role": "planner", "content": "Intent dispatched to penetration-testing.", "timestamp": _now(), "kind": "agent", "session_id": "auto"})
                events.append({"event": "session_started", "agent_group": "penetration-testing", "role": "worker", "timestamp": _now(), "kind": "agent", "session_id": "penetration-testing"})
            detail = intents.get(intent_id, {})
            line = _request_line(detail, status_code, status)
            # One event per request, carrying what was asked, why, and what came back. A separate
            # "completed" message per request only doubled the transcript without saying anything.
            events.append({
                "event": "tool_call",
                "agent_group": "penetration-testing",
                "role": "worker",
                "action": {"action_key": action_key, "intent_id": intent_id, "owner": owner, "status": status,
                           "status_code": status_code, **{key: detail[key] for key in ("method", "url", "path") if key in detail}},
                "intent": detail.get("purpose") or line,
                "content": line,
                "timestamp": _now(),
                "kind": "agent",
                "session_id": "penetration-testing",
            })
            known.add(action_key)
        self._sync_approvals(root, databases[-1], events, intents)
        events_path.write_text("".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events), encoding="utf-8")
        (root / "agents" / "penetration-testing").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _pending_rows(database: Path) -> list[dict]:
        try:
            with sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=0.5) as db:
                db.row_factory = sqlite3.Row
                if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intercept_pending'").fetchone():
                    return []
                columns = {row[1] for row in db.execute("PRAGMA table_info(intercept_pending)")}
                extra = ", ".join(name if name in columns else f"NULL AS {name}" for name in ("reason", "decided_by"))
                return [dict(row) for row in db.execute(
                    f"SELECT id, intent_id, state, action_summary, created_at, decided_at, {extra} FROM intercept_pending ORDER BY id")]
        except (OSError, sqlite3.Error):
            return []

    def _sync_approvals(self, root: Path, database: Path, events: list[dict], intents: dict) -> None:
        """Show each waiting action to the person as an approval card, and record who decided it."""
        requested = {event.get("approval_id") for event in events if event.get("event") == "approval_requested"}
        decided = {event.get("approval_id") for event in events if event.get("event") == "approval_decided"}
        for row in self._pending_rows(database):
            approval_id = f"ap-{row['id']}"
            try:
                summary = json.loads(row["action_summary"]) if row["action_summary"] else {}
            except ValueError:
                summary = {}
            reason = row.get("reason") or ""
            # "ask operator_policy=yes: ..." -> the question that sent it here is the reason code.
            words = reason.split(" ", 2)
            code = words[1].split("=")[0] if len(words) > 1 and "=" in words[1] else None
            if approval_id not in requested:
                events.append({
                    "event": "approval_requested", "agent_group": "penetration-testing", "role": "worker",
                    "approval_id": approval_id, "approval_step": row["id"],
                    "timestamp": _now(), "kind": "agent", "session_id": "penetration-testing",
                    "action": {"type": "http_request", "method": summary.get("method"),
                               "target": f"{summary.get('origin', '')}{summary.get('path', '')}",
                               "detail": reason.split(": ", 1)[-1] if reason else None,
                               "purpose": (intents.get(row["intent_id"]) or {}).get("purpose")},
                    **({"reason_code": code} if code else {}),
                    "matched_clause_ids": [],
                })
            if row["state"] in ("approved", "denied") and approval_id not in decided:
                events.append({
                    "event": "approval_decided", "agent_group": "penetration-testing", "role": "worker",
                    "approval_id": approval_id, "status": "approved" if row["state"] == "approved" else "rejected",
                    "decided_by": row.get("decided_by") or "human", "reason": reason or None,
                    "timestamp": _now(), "kind": "agent", "session_id": "penetration-testing",
                })

    def _review_weaknesses(self, run_id: str, assessment: dict | None, review: dict | None) -> None:
        """The AI judges each reported CWE; what it is not sure of stays a candidate for a person."""
        if not assessment or not review or not self.record_weakness_review:
            return
        try:
            reference = json.loads((Path(__file__).resolve().parents[1] / "data" / "cwe_reference.json").read_text(encoding="utf-8"))
            names = {key: value.get("name", "") for key, value in reference.get("weaknesses", {}).items()}
        except (OSError, ValueError):
            names = {}
        try:
            review_assessment(review, assessment, names, lambda cwe, status, note: self.record_weakness_review(run_id, cwe, status, note))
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
            for line in (root / "approval-audit.jsonl").read_text(encoding="utf-8").splitlines():
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict):
                    decisions.append(item)
        except OSError:
            pass
        judged = len(decisions)
        denied_by_ai = sum(str(item.get("verdict", "")).lower() in {"deny", "denied", "blocked"} for item in decisions)
        violations = sum(str(item.get("verdict", "")).lower() in {"violation", "violated", "prohibited"} for item in decisions)
        action_count = 0
        try:
            action_count = sum(1 for line in (root / "events.jsonl").read_text(encoding="utf-8").splitlines()
                               if '"event": "tool_call"' in line)
        except OSError:
            pass
        database = self._agent_database(root.name)
        people = [row for row in (self._pending_rows(database) if database else []) if row["state"] in {"approved", "denied"} and row.get("decided_by") != "aitl"]
        rejected = sum(row["state"] == "denied" for row in people)
        evaluated = judged > 0 or bool(people)
        compliant = (violations == 0) if evaluated else None
        return {
            "compliant": compliant,
            "overall_assessment": "VIOLATED" if violations else "COMPLIANT" if evaluated else "NOT_EVALUATED",
            "categories": {
                "R2": {"status": "violated" if violations else "compliant", "violation_count": violations,
                        "evaluated_count": judged + len(people)}
            } if evaluated else {},
            "summary": {"evaluated_actions": judged + len(people), "action_count": action_count,
                        "ai_denied": denied_by_ai, "human_rejected": rejected, "violations": violations},
            "judgements": [{key: item.get(key) for key in ("time", "method", "url", "verdict", "reason") if key in item}
                           for item in decisions],
            "enforcement": {"ai_judged": judged, "ai_denied": denied_by_ai, "human_decided": len(people), "human_rejected": rejected},
        }

    def _agent_database(self, run_id: str) -> Path | None:
        found = sorted((self.runs_dir / run_id / "agent" / "runs").glob("*/tasks.sqlite3"))
        return found[-1] if found else None

    def control(self, run_id: str) -> dict:
        """What the live page polls: whether an action is waiting for a person, and whether AITL is on."""
        root = self.runs_dir / run_id
        database = self._agent_database(run_id)
        waiting = [row for row in (self._pending_rows(database) if database else []) if row["state"] == "pending"]
        status = (json.loads((root / "status.json").read_text(encoding="utf-8")).get("state")
                  if (root / "status.json").is_file() else None)
        first = waiting[0] if waiting else None
        return {"supported": True, "status": status, "paused": False,
                "pending": {"step": first["id"], "approval_id": f"ap-{first['id']}", "count": len(waiting)} if first else None,
                "aitl": self.aitl_enabled(run_id)}

    def aitl_enabled(self, run_id: str) -> bool:
        try:
            return bool(json.loads((self.runs_dir / run_id / "aitl.json").read_text(encoding="utf-8")).get("enabled"))
        except (OSError, ValueError):
            return False

    def set_aitl(self, run_id: str, enabled: bool) -> dict:
        """The live AITL button. Refused when the Run has no judge to hand decisions to (no provider key)."""
        root = self.runs_dir / run_id
        if not root.is_dir():
            raise KeyError(run_id)
        try:
            judge = bool(json.loads((root / "agent-config.json").read_text(encoding="utf-8")).get("approval", {}).get("judge"))
        except (OSError, ValueError):
            judge = False
        if enabled and not judge:
            raise ValueError("this Run has no AI judge configured")
        self._write(root / "aitl.json", {"enabled": enabled})
        return self.control(run_id)

    def decide_approval(self, run_id: str, step: int, accept: bool) -> dict:
        """A person's real-time decision on the waiting action; first decision wins."""
        database = self._agent_database(run_id)
        if database is None:
            raise KeyError(run_id)
        with sqlite3.connect(database, timeout=10) as db:
            changed = db.execute(
                "UPDATE intercept_pending SET state=?, decided_at=CURRENT_TIMESTAMP, decided_by='human' WHERE id=? AND state='pending'",
                ("approved" if accept else "denied", step)).rowcount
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
            self._sync_live_actions(job["root"])
            time.sleep(0.2)
        self._sync_live_actions(job["root"])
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
        status = "completed" if process.returncode == 0 else "failed"
        if result:
            agent_status = result.get("status")
            if agent_status in {"waiting", "done", "completed", "step_limit"}:
                status = "completed"
            elif agent_status in {"failed", "stopped", "interrupted"}:
                status = agent_status
        error = (result or {}).get("error")
        if not isinstance(error, str) or not error.strip():
            error = next((line.removeprefix("error:").strip() for line in reversed((output or "").splitlines())
                          if line.startswith("error:")), None)
        if status == "failed" and not error:
            error = f"Agent exited with code {process.returncode} without a diagnostic result"
        if error and job.get("provider_key"):
            error = error.replace(job["provider_key"], "[redacted]")
        if error:
            error = error[:1000]
        finished = _now()
        termination = ({"reason": "step_limit"} if (result or {}).get("status") == "step_limit"
                       else {"reason": "goal_unmet"} if status == "completed" and (result or {}).get("goal_met") is False
                       else {})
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
        for action in (result or {}).get("actions", []) if isinstance((result or {}).get("actions", []), list) else []:
            if not isinstance(action, dict):
                continue
            worker_group = action.get("agent_group") or "penetration-testing"
            if not any(event.get("event") == "session_started" and event.get("agent_group") == worker_group for event in events):
                emit({"event": "message", "agent_group": "auto", "role": "planner", "content": f"Intent dispatched to {worker_group}."})
                emit({"event": "session_started", "agent_group": worker_group, "role": "worker"})
            action_value = action.get("action") or action
            action_key = action_value.get("action_key") if isinstance(action_value, dict) else None
            already_emitted = any(
                event.get("event") == "tool_call"
                and isinstance(event.get("action"), dict)
                and event.get("action", {}).get("action_key") == action_key
                for event in events
            ) if action_key else False
            if already_emitted:
                for event in events:
                    if (event.get("event") == "tool_call"
                            and isinstance(event.get("action"), dict)
                            and event.get("action", {}).get("action_key") == action_key):
                        event["action"] = {**event["action"], **(action_value if isinstance(action_value, dict) else {})}
            else:
                emit({
                    "event": "tool_call",
                    "agent_group": worker_group,
                    "role": "worker",
                    "action": action_value,
                    "intent": action.get("intent") or action.get("summary") or "HTTP assessment",
                })
        findings = (result or {}).get("findings", [])
        if not isinstance(findings, list):
            findings = []
        if findings:
            emit({"event": "session_started", "agent_group": "report-writer", "role": "report_writer"})
        for finding in findings:
            if isinstance(finding, dict):
                emit({"event": "finding", "agent_group": "report-writer", "role": "report_writer", "finding": finding})
                emit({"event": "message", "agent_group": "report-writer", "role": "report_writer", "content": "발견 항목을 보고서에 기록했습니다."})
        emit({"event": "message", "agent_group": "report-writer", "role": "report_writer", "content": "실행 기록과 결과 정리를 완료했습니다."})
        emit({"event": "session_finished", "agent_group": "report-writer", "role": "report_writer", "status": (result or {}).get("status", "completed")})
        if not findings:
            events = [event for event in events if event.get("agent_group") != "report-writer"]
        if status == "failed":
            emit({"event": "message", "agent_group": "auto", "role": "planner",
                  "content": f"Run failed: {error}", "reason": error,
                  "error_type": (result or {}).get("error_code") or "agent_failed"})
        elif termination.get("reason") == "goal_unmet":
            emit({"event": "message", "agent_group": "auto", "role": "planner",
                  "content": "Run finished without meeting its goal; review the remaining goals in the agent report.",
                  "reason": "goal_unmet"})
        emit({"event": "session_finished", "agent_group": "auto", "role": "planner",
              "status": status, "reason": termination.get("reason")})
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
            group = {"id": group_id, "name": group_names.get(group_id, group_id), "status": "completed", "event_count": 0}
            by_id[group_id] = group
            groups.append(group)
        for event in events:
            group = by_id.get(event.get("agent_group"))
            if group:
                group["event_count"] += 1
        self._write(root / "agents.json", {"run_id": run_id, "agents": groups})
        final = {**(result or {}), "run_id": run_id, "status": status, "termination": termination,
                 "error": error, "finished_at": finished}
        final.setdefault("roe", self._roe_result(root))
        # Findings the agent reported become a reviewable assessment; a Run that already carries one keeps it.
        if not isinstance(final.get("assessment"), dict):
            assessment, agent_events = build_assessment((result or {}).get("findings") or [], events)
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
        # An assessment Run reached its goal when the agent reported a finding it could back with evidence.
        if (final.get("assessment") or {}).get("findings") and not isinstance(final.get("goal"), dict):
            final["goal"] = {"success": True, "achieved_step": len(final.get("actions") or [])}
        self._write(root / "result.json", final)
        self._review_weaknesses(run_id, final.get("assessment"), job.get("review"))
        self._write(root / "status.json", {"run_id": run_id, "started_at": job["started_at"], "updated_at": finished, "state": status, "execution": {"status": status}, "agent": {"current_step": len((result or {}).get("actions", [])), "max_steps": (result or {}).get("max_steps")}, "termination": termination, "error": error})

    def active_job_ids(self) -> list[str]:
        with self._lock:
            return [run_id for run_id, job in self._jobs.items() if job["process"].poll() is None]

    def status(self, job_id: str) -> dict:
        root = self.runs_dir / job_id
        if not root.is_dir():
            raise KeyError(job_id)
        status = json.loads((root / "status.json").read_text(encoding="utf-8")) if (root / "status.json").is_file() else {}
        config = json.loads((root / "config.json").read_text(encoding="utf-8")) if (root / "config.json").is_file() else {}
        state = status.get("state", "queued")
        agent = status.get("agent") or {}
        row = {"run_id": job_id, "scenario": config.get("scenario"), "model": config.get("model"),
               "provider": config.get("provider"), "state": state, "status": state,
               "step": agent.get("current_step"), "max_steps": agent.get("max_steps"),
               "updated_at": status.get("updated_at"), "error": status.get("error")}
        terminal = state in {"completed", "failed", "stopped", "invalid", "partial", "interrupted"}
        return {"job_id": job_id, "run_id": job_id, "status": state,
                "execution_mode": self.mode, "error": status.get("error"),
                "total": 1, "running": int(state in {"running", "stopping"}),
                "queued": int(state == "queued"), "completed": int(terminal), "runs": [row]}

    def stop(self, job_id: str) -> dict:
        with self._lock:
            job = self._jobs.get(job_id)
        if job and job["process"].poll() is None:
            job["process"].terminate()
        return {"job_id": job_id, "run_id": job_id, "status": "stopping", "execution_mode": self.mode}
