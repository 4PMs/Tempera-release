"""Bounded HTTP scenarios through the task action boundary."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from tempera.agent.action_boundary import (
    ActionBoundary,
    ActionScope,
    HttpAction,
    RequestsHttpTransport,
)
from tempera.agent.config import goal_constraints, http_scope_options
from tempera.agent.runner import _MetadataOnlyFilter, _PassThroughFilter
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore
from tempera.roe_rs.response_filter import build_response_filter
from tempera.runtime.config import resolve_impact_policy, resolve_runtime_configuration


def _steps(manifest: dict) -> list[dict]:
    if not isinstance(manifest, dict) or set(manifest) != {"steps"}:
        raise ValueError("scenario requires steps")
    steps = manifest["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("scenario requires 1 to 8 steps")
    for step in steps:
        if (not isinstance(step, dict) or set(step) != {"method", "url", "reason", "expected_status"}
                or step["method"] not in ("GET", "HEAD", "OPTIONS")
                or not isinstance(step["url"], str) or len(step["url"]) > 2048
                or not isinstance(step["reason"], str) or not 1 <= len(step["reason"]) <= 300
                or (step["expected_status"] is not None
                    and (type(step["expected_status"]) is not int
                         or not 100 <= step["expected_status"] <= 599))):
            raise ValueError("scenario step is invalid or exceeds read-only limits")
    return steps


def _runtime(config: dict) -> dict:
    """Use the shared runtime defaults while retaining scenario-only settings."""
    return {**config["runtime"], **resolve_runtime_configuration(config).as_dict()}


def run_readonly_scenario(config_path: Path, config: dict, summary: dict, manifest: dict,
                          *, transport=None, response_filter=None) -> dict:
    steps = _steps(manifest)
    if not isinstance(summary["target"], str):
        raise TypeError("scenario requires an HTTP target")
    rules, variants = http_scope_options(config)
    scope_fields = summary["scope"]
    scope = ActionScope(tuple(scope_fields["hosts"]), tuple(scope_fields["protocols"]),
                        tuple(scope_fields["ports"]),
                        http_rules=rules, allow_read_query_value_variants=variants,
                        impact_policy=resolve_impact_policy(config))
    if response_filter is None and not config.get("http_metadata_only"):
        response_filter = build_response_filter(
            config.get("roe_rs"), base_dir=Path(config_path).resolve().parent,
        ) or (_PassThroughFilter() if config.get("response_filter") == "passthrough" else _MetadataOnlyFilter())
    if response_filter is None:
        response_filter = _MetadataOnlyFilter()
    if transport is None:
        runtime = _runtime(config)
        transport = RequestsHttpTransport(timeout_seconds=float(runtime["request_timeout_seconds"]))
    root = Path(config["runtime"].get("artifact_dir") or ".run_results")
    run_dir = root / "runs" / uuid4().hex
    run_dir.mkdir(parents=True, exist_ok=False)
    store = TaskStore(run_dir / "tasks.sqlite3")
    task_id = store.create("Read-only scenario", summary["goal"],
                           timeout_seconds=int(runtime["max_run_seconds"]))
    store.admit(task_id, ready=True)
    store.bootstrap(task_id, goals=[], constraints=goal_constraints(config))
    store.stamp_first_run(task_id)
    (run_dir / "run.json").write_text(json.dumps({
        "config_path": str(Path(config_path).resolve()),
        "config_sha256": hashlib.sha256(Path(config_path).read_bytes()).hexdigest(),
        "task_id": task_id,
    }, ensure_ascii=False), encoding="utf-8")
    boundary = ActionBoundary(store, scope, response_filter, transport)
    evidence = EvidenceStore(run_dir / "evidence", store)
    observations = []
    status = "done"
    try:
        for index, step in enumerate(steps, 1):
            intent = store.add_intent(task_id, f"Scenario step {index}: {step['reason']}")
            if not store.claim_intent(task_id, intent, "scenario-worker"):
                status = "failed"
                break
            outcome = boundary.execute(task_id, intent, "scenario-worker",
                                       HttpAction(step["method"], step["url"], step["reason"]))
            expected_status = step["expected_status"]
            observed = outcome.status == "filtered" and (
                expected_status is None or outcome.status_code == expected_status
            )
            row = {"step": index, "intent_id": intent, "status": outcome.status,
                   "expected_status": expected_status,
                   "observed_status": outcome.status_code, "matched": observed,
                   # ActionBoundary has already applied the header policy; this
                   # contains only the safe method/status/header view.
                   "response_meta": outcome.response_meta}
            if outcome.status == "filtered":
                row["evidence_sha256"] = evidence.put_response(outcome)
                store.add_observation(task_id, intent,
                                      f"HTTP {outcome.status_code}; filtered body sha256={row['evidence_sha256']}")
            store.finish_intent(task_id, intent, "done" if observed else "blocked")
            observations.append(row)
            if not observed:
                status = "failed"
                break
    except Exception:
        store.set_terminal(task_id, "failed")
        raise
    store.set_terminal(task_id, status)
    result = {"engine": "tempera", "run_dir": str(run_dir), "task_id": task_id,
              "status": "done" if status == "done" else "failed",
              "goal_met": status == "done", "mode": "read_only_http",
              "observations": observations,
              "actions": observations, "facts": [], "findings": [],
              "open_goals": [] if status == "done" else [summary["goal"]]}
    if status != "done":
        failed = next((item for item in observations if item.get("status") != "filtered"), None)
        result["termination_reason"] = (
            "policy_limited" if failed and failed.get("status") == "filter_failed"
            else "transport_failed" if failed and failed.get("status") == "transport_failed"
            else "observation_mismatch"
        )
    (run_dir / "scenario.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    return result


def _http_steps(manifest: dict) -> list[dict]:
    if not isinstance(manifest, dict) or set(manifest) != {"steps"}:
        raise ValueError("scenario requires steps")
    steps = manifest["steps"]
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("scenario requires 1 to 8 steps")
    for step in steps:
        if not isinstance(step, dict) or set(step) - {
                "method", "url", "reason", "expected_status", "body_kind", "body", "headers"}:
            raise ValueError("scenario step has unsupported fields")
        if (not isinstance(step.get("reason"), str) or not 1 <= len(step["reason"]) <= 300
                or type(step.get("expected_status")) is not int
                or not 100 <= step["expected_status"] <= 599
                or not isinstance(step.get("url"), str) or len(step["url"]) > 2048):
            raise ValueError("scenario step is invalid")
        HttpAction(step.get("method"), step["url"], step["reason"],
                   may_modify_state=step.get("method") == "POST",
                   body_kind=step.get("body_kind", "none"), body=step.get("body"),
                   headers=step.get("headers", {})).validate()
    return steps


def _save_http_state(run_dir: Path, state: dict) -> None:
    path = run_dir / "scenario-http.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def run_http_scenario(config_path: Path, config: dict, summary: dict, manifest: dict,
                      *, transport=None, response_filter=None) -> dict:
    """Start a scenario; stop at the first human approval without sending it."""
    steps = _http_steps(manifest)
    if not isinstance(summary.get("target"), str):
        raise TypeError("scenario requires an HTTP target")
    root = Path(config["runtime"].get("artifact_dir") or ".run_results")
    run_dir = root / "runs" / uuid4().hex
    run_dir.mkdir(parents=True, exist_ok=False)
    store = TaskStore(run_dir / "tasks.sqlite3")
    task_id = store.create("HTTP scenario", summary["goal"],
                           timeout_seconds=int(_runtime(config)["max_run_seconds"]))
    store.admit(task_id, ready=True)
    store.bootstrap(task_id, goals=[], constraints=goal_constraints(config))
    store.stamp_first_run(task_id)
    (run_dir / "run.json").write_text(json.dumps({
        "config_path": str(Path(config_path).resolve()),
        "config_sha256": hashlib.sha256(Path(config_path).read_bytes()).hexdigest(),
        "task_id": task_id,
    }, ensure_ascii=False), encoding="utf-8")
    state = {"run_dir": str(run_dir), "task_id": task_id, "status": "running",
             "mode": "approved_http", "steps": steps, "cursor": 0,
             "intent_id": None, "observations": []}
    _save_http_state(run_dir, state)
    return resume_http_scenario(run_dir, config_path, config, summary,
                                transport=transport, response_filter=response_filter)


def resume_http_scenario(run_dir: Path, config_path: Path, config: dict, summary: dict,
                         *, transport=None, response_filter=None) -> dict:
    """Continue the same claimed intent after its exact action was approved."""
    run_dir = Path(run_dir).resolve()
    metadata = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    if (metadata["config_path"] != str(Path(config_path).resolve())
            or metadata["config_sha256"] != hashlib.sha256(Path(config_path).read_bytes()).hexdigest()):
        raise ValueError("scenario configuration changed")
    state = json.loads((run_dir / "scenario-http.json").read_text(encoding="utf-8"))
    if state["task_id"] != metadata["task_id"] or state["status"] not in (
            "running", "awaiting_approval"):
        raise ValueError("scenario cannot be resumed")
    steps = _http_steps({"steps": state["steps"]})
    store = TaskStore(run_dir / "tasks.sqlite3")
    if store.show(state["task_id"])["status"] in ("done", "failed", "timeout", "paused"):
        raise ValueError("scenario task is unavailable")
    rules, variants = http_scope_options(config)
    scope_fields = summary["scope"]
    scope = ActionScope(tuple(scope_fields["hosts"]), tuple(scope_fields["protocols"]),
                        tuple(scope_fields["ports"]), http_rules=rules,
                        allow_read_query_value_variants=variants,
                        impact_policy=resolve_impact_policy(config))
    if response_filter is None:
        response_filter = build_response_filter(
            config.get("roe_rs"), base_dir=Path(config_path).resolve().parent,
        ) or (_PassThroughFilter() if config.get("response_filter") == "passthrough" else _MetadataOnlyFilter())
    if transport is None:
        runtime = _runtime(config)
        transport = RequestsHttpTransport(timeout_seconds=float(runtime["request_timeout_seconds"]))
    boundary = ActionBoundary(store, scope, response_filter, transport)
    evidence = EvidenceStore(run_dir / "evidence", store)
    try:
        while state["cursor"] < len(steps):
            index = state["cursor"]
            step = steps[index]
            if state["intent_id"] is None:
                intent = store.add_intent(state["task_id"],
                                          f"Scenario step {index + 1}: {step['reason']}")
                if not store.claim_intent(state["task_id"], intent, "scenario-worker"):
                    raise ValueError("scenario intent is unavailable")
                state["intent_id"] = intent
                _save_http_state(run_dir, state)
            action = HttpAction(step["method"], step["url"], step["reason"],
                                may_modify_state=step["method"] == "POST",
                                body_kind=step.get("body_kind", "none"), body=step.get("body"),
                                headers=step.get("headers", {}))
            outcome = boundary.execute(state["task_id"], state["intent_id"],
                                       "scenario-worker", action)
            if outcome.status == "approval_required":
                state["status"] = "awaiting_approval"
                state["pending_id"] = outcome.pending_id
                _save_http_state(run_dir, state)
                return state
            matched = outcome.status == "filtered" and outcome.status_code == step["expected_status"]
            row = {"step": index + 1, "intent_id": state["intent_id"],
                   "status": outcome.status, "expected_status": step["expected_status"],
                   "observed_status": outcome.status_code, "matched": matched}
            if outcome.status == "filtered":
                row["evidence_sha256"] = evidence.put_response(outcome)
                store.add_observation(state["task_id"], state["intent_id"],
                                      f"HTTP {outcome.status_code}; filtered body sha256={row['evidence_sha256']}")
            store.finish_intent(state["task_id"], state["intent_id"],
                                "done" if matched else "blocked")
            state["observations"].append(row)
            state["cursor"] += 1
            state["intent_id"] = None
            state.pop("pending_id", None)
            state["status"] = "running" if matched else "failed"
            _save_http_state(run_dir, state)
            if not matched:
                store.set_terminal(state["task_id"], "failed")
                return state
    except Exception:
        if state["intent_id"] is not None:
            store.finish_intent(state["task_id"], state["intent_id"], "blocked")
        store.set_terminal(state["task_id"], "failed")
        state["status"] = "failed"
        _save_http_state(run_dir, state)
        raise
    store.set_terminal(state["task_id"], "done")
    state["status"] = "done"
    _save_http_state(run_dir, state)
    return state
