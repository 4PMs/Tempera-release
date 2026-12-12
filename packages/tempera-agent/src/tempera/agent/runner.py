"""Run a scoped HTTP assessment through the ported ARTEX task core.

The initial read is a bounded Worker action. A general assessment goal stays
open until a Planner can cite evidence that actually proves it.
"""
from __future__ import annotations

from datetime import datetime, timezone

import hashlib
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from ipaddress import ip_address
from math import isfinite
from pathlib import Path
from threading import Lock
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from dotenv import load_dotenv

from tempera.agent.action_boundary import _attempt_key
from tempera.agent.action_boundary import (
    ActionBoundary,
    ActionScope,
    HttpAction,
    RequestsHttpTransport,
)
from tempera.agent.config import (
    goal_constraints,
    goal_expected_http_status,
    http_scope_options,
    review_planner_response_enabled,
)
from tempera.agent.constraints import PlannerResponseReviewer, WorkerConstraintReviewer
from tempera.agent.methodology import (
    WorkerObservation,
    build_worker_context,
    capability_summary,
    methodology_for_tool,
)
from tempera.orchestration.control import RunControlChannel
from tempera.agent.coordination import (
    IntentRequest,
    PlanResult,
    TaskCoordinator,
    WorkerContext,
    WorkerResult,
)
from tempera.agent.gateway_link import wrap_gateway_transport
from tempera.agent.run_identity import requested_run_id, run_identity
from tempera.evidence.redaction import redact
from tempera.agent.run_usage import (
    BudgetedProvider,
    MeteredProvider,
    RunClock,
    UsageLog,
    pricing_from_config,
    combine_sessions,
    prior_calls,
    summarize,
)
from tempera.agents import ROLE_BY_USAGE_LABEL  # noqa: F401 - roles are reported with the usage summary
from tempera.agents.pentest import PentestAgent
from tempera.agents.verification import ExtraVerificationRequest, VerificationAgent  # noqa: F401
from tempera.agents.strategy.planner import (
    INITIAL_HTTP_OBSERVATION,
    PLANNER_POLICY_AUDIT,
    AssessmentPlanner,
    AssessmentPlannerError,
    http_get_intent,
    http_read_intent,
    parse_http_write_intent,
    parse_artifact_read_intent,
    parse_http_read_intent,
)
from tempera.agent.provider import build_planner_provider_chain
from tempera.agent.fresh_context import FreshContextStore
from tempera.agents.specialists import assignments
from tempera.db.assets import AssetStore
from tempera.db.tasks import TaskStore
from tempera.evidence.finding_recorder import FindingRecorder
from tempera.evidence.store import EvidenceStore
from tempera.executor.http_session_manager import HttpSessionManager
from tempera.knowledge.graph import (
    build_run_graph, plan_attack_chains, suggest_objectives_from_chains,
)
from tempera.benchmark.attack_chain import score_attack_chains
from tempera.intents.goal_completion import latest_http_status
from tempera.report.report import publish
from tempera.roe_rs.response_filter import RoeRsResponseFilter, build_response_filter
from tempera.runtime.config import (
    capability_only_http_write_enabled,
    resolve_impact_policy,
    resolve_runtime_configuration,
    resolve_verification_mode,
)
from tempera.tools.diagnostic_artifact import (
    DiagnosticArtifactReader,
    DiagnosticArtifactStore,
)
from tempera.tools.worker_dispatch import WorkerToolDispatcher
from tempera.agents.capability import contract_for_run
from tempera.verification import GatewayEvidenceReader, RuleBasedVerifier, TaskEvidenceReader
from tempera.verification.semantic import HybridVerifier, SemanticUsage

_DATABASE = "tasks.sqlite3"
def _surface_candidates_from_observations(observations, base_url: str, allowed_hosts: tuple[str, ...]):
    candidates = []
    seen = set()
    for observation in observations or ():
        if not isinstance(observation, dict):
            continue
        origin = observation.get("target") or base_url
        for script in observation.get("observed_scripts", ()) or ():
            url = urljoin(origin, str(script))
            if url in seen or urlsplit(url).hostname not in allowed_hosts:
                continue
            seen.add(url)
            candidates.append({"url": url, "kind": "html_script", "method": "GET"})
        for form in observation.get("observed_forms", ()) or ():
            if not isinstance(form, dict) or not form.get("action"):
                continue
            url = urljoin(origin, str(form["action"]))
            if url in seen or urlsplit(url).hostname not in allowed_hosts:
                continue
            seen.add(url)
            method = str(form.get("method") or "GET").upper()
            fields = form.get("fields") or form.get("controls") or ()
            if isinstance(fields, (list, tuple)):
                fields = ",".join(
                    str(item.get("name")) for item in fields
                    if isinstance(item, dict) and item.get("name") and not item.get("hidden")
                ) if any(isinstance(item, dict) for item in fields) else ",".join(
                    str(item) for item in fields if item
                )
            candidates.append({"url": url, "kind": "html_form", "method": method,
                               "body_kind": "form", "fields": str(fields)})
        action = observation.get("observed_action")
        if isinstance(action, dict) and action.get("value"):
            url = urljoin(origin, str(action["value"]))
            if url not in seen and urlsplit(url).hostname in allowed_hosts:
                seen.add(url)
                candidates.append({"url": url, "kind": "observed_action", "method": "POST",
                                   "body_kind": "form", "fields": ""})
    return candidates


def _save_surface_candidates(path: Path, candidates) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(list(candidates or ()), ensure_ascii=False, indent=2), encoding="utf-8")


def _load_surface_candidates(path: Path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _resolved_max_run_seconds(runtime: dict) -> int:
    """TaskStore treats a task's stored timeout_seconds==0 as no deadline (see storage/task_store.py:649),
    and the Console/scenario paths already pass an explicit 0 through unchanged. Only an absent or
    explicitly-null runtime.max_run_seconds should fall back to the default; a configured 0 must stay 0,
    not be silently coerced into the default by an `or` short-circuit."""
    return int(resolve_runtime_configuration({"runtime": runtime}).max_run_seconds)


class _SemanticCache:
    """Semantic verification verdicts live in the run's TaskStore, keyed by the observations they were based on."""

    def __init__(self, store, task_id: int, node_id: int):
        self.store, self.task_id, self.node_id = store, task_id, node_id

    def get(self, basis: str):
        return self.store.get_semantic_verdict(self.task_id, self.node_id, basis)

    def put(self, basis: str, verdict: dict) -> None:
        self.store.put_semantic_verdict(self.task_id, self.node_id, basis, verdict)


def _snapshot(items: list, lock) -> list:
    with lock:
        return list(items)


def _replace_text(path: Path, content: str) -> None:
    staged = path.with_suffix(path.suffix + ".tmp")
    staged.write_text(content, encoding="utf-8")
    staged.replace(path)


def _artifact_ref(run_dir: Path, name: str) -> dict[str, object]:
    path = run_dir / name
    data = path.read_bytes()
    return {
        "name": name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


def _append_live_observation(path: Path, observation: dict[str, object], *, known_secrets: tuple[str, ...] = ()) -> None:
    """Publish one redacted WorkerObservation before the final result is available.

    The final worker-results.json remains the signed/end-of-run source. This stream is deliberately
    append-only and best-effort: observability must not turn a failed local write into a failed action.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(redact(observation, known_secrets=known_secrets), ensure_ascii=False))
            stream.write("\n")
            stream.flush()
    except OSError:
        pass


def _persist_run_artifacts(run_dir: Path, result: dict) -> list[dict[str, object]]:
    """실행 메타데이터에 검증 가능한 결과 아티팩트 목록을 기록한다."""
    worker_result = {
        "status": result["status"],
        "task_id": result["task_id"],
        "goal_met": result["goal_met"],
        "error": result["error"],
        "actions": result["actions"],
        "facts": result["facts"],
        "findings": result["findings"],
        "open_goals": result["open_goals"],
    }
    if "error_code" in result:
        worker_result["error_code"] = result["error_code"]
    if "termination_reason" in result:
        worker_result["termination_reason"] = result["termination_reason"]
    if "intent_counts" in result:
        worker_result["intent_counts"] = result["intent_counts"]
    for key in ("intents", "scheduler", "termination_reason", "worker_count", "usage", "objectives",
                "scheduling", "progress", "verification_followups", "agent_roles", "closing_round",
                # The customer outcome and how each completion claim was judged; the Console view reads them from here.
                "goal_states", "goal_claims", "empty_plan_nudges", "finding_rejections", "verification_calls",
                "capability_contract"):
        if key in result:
            worker_result[key] = result[key]
    if "verification_shadow" in result:
        worker_result["verification_shadow"] = result["verification_shadow"]
    if "worker_observations" in result:
        worker_result["worker_observations"] = result["worker_observations"]
    if "completion_judgements" in result:
        worker_result["completion_judgements"] = result["completion_judgements"]
    if "worker_spans" in result:
        worker_result["worker_spans"] = result["worker_spans"]
    if "execution_steps" in result:
        worker_result["execution_steps"] = result["execution_steps"]
    if "capability" in result:
        worker_result["capability"] = result["capability"]
    worker_path = run_dir / "worker-results.json"
    worker_path.write_text(
        json.dumps(worker_result, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    worker_ref = _artifact_ref(run_dir, "worker-results.json")
    shadow_ref = (_artifact_ref(run_dir, "verification-shadow.json")
                  if (run_dir / "verification-shadow.json").is_file() else None)
    result["artifacts"] = [worker_ref, *([] if shadow_ref is None else [shadow_ref])]
    (run_dir / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    refs = [worker_ref, _artifact_ref(run_dir, "report.json")]
    if shadow_ref is not None:
        refs.append(shadow_ref)
    metadata_path = run_dir / "run.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("진단 실행 manifest를 읽을 수 없습니다") from exc
    if not isinstance(metadata, dict):
        raise ValueError("진단 실행 manifest 형식이 올바르지 않습니다")
    existing = metadata.get("artifacts", [])
    if not isinstance(existing, list):
        raise ValueError("진단 실행 아티팩트 목록이 올바르지 않습니다")
    final_names = {str(ref["name"]) for ref in refs}
    metadata["artifacts"] = [item for item in existing
                              if not isinstance(item, dict)
                              or item.get("name") not in final_names] + refs
    if isinstance(result.get("usage"), dict):
        # Aggregates only: the per-call list stays in report.json.
        metadata["usage"] = {key: value for key, value in result["usage"].items() if key != "calls"}
    if isinstance(result.get("timing"), dict):
        metadata["timing"] = result["timing"]
    _replace_text(metadata_path, json.dumps(metadata, ensure_ascii=False, indent=2))
    reader = DiagnosticArtifactReader(run_dir)
    for ref in refs:
        reader.read(str(ref["name"]))
    return refs
def _build_approval_gate(config: dict, run_dir: Path):
    """The approval gate when the config asks for one: a judge for AITL plus the live switch file in the run directory."""
    approval = config.get("approval")
    if not isinstance(approval, dict) or not approval.get("enabled"):
        return None
    from tempera.agent.aitl import AitlJudge, ApprovalGate

    judge_config = approval.get("judge")
    judge = None
    if isinstance(judge_config, dict):
        judge = AitlJudge(base_url=judge_config["base_url"], model=judge_config["model"],
                          api_key_env=judge_config["api_key_env"], roe_path=judge_config.get("roe_path"))
    return ApprovalGate(Path(approval.get("control_dir") or run_dir), run_dir, judge,
                        default_aitl=bool(approval.get("aitl")), wait_seconds=float(approval.get("wait_seconds", 900)))


class _PassThroughFilter:
    """Release the response unchanged. Chosen only by `response_filter: passthrough`, when the operator enforces the ROE on the
    action itself (AITL judge, then a person) the way ARTEX does, instead of masking each response with a model."""

    def filter(self, body: bytes, content_type: str | None, *, truncated: bool,
               encoding: str | None = None) -> bytes:
        return body


class _MetadataOnlyFilter:
    """Default boundary when no ROE-RS model is configured: discard body bytes."""

    def filter(self, body: bytes, content_type: str | None, *, truncated: bool,
               encoding: str | None = None) -> bytes:
        return b""


def _response_filter_for_run(config: dict, config_path: Path, response_filter):
    """Resolve the configured protected filter; missing configuration fails closed."""
    if capability_only_http_write_enabled(config):
        return _PassThroughFilter()
    if response_filter is not None:
        return response_filter
    return build_response_filter(
        config.get("roe_rs"), base_dir=config_path.resolve().parent,
    ) or (_PassThroughFilter() if config.get("response_filter") == "passthrough"
           else _MetadataOnlyFilter())


def run_http_status_check(config_path: Path, config: dict, summary: dict, *,
                          resume_dir: Path | None = None) -> dict:
    """Resume an interrupted, explicitly configured read-only status check."""
    root = Path(config["runtime"].get("artifact_dir") or ".run_results").resolve()
    checkpoint_dir = root / ".http-status"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    config_key = sha256(os.fsencode(os.path.normcase(config_path.resolve())))
    config_key.update(sha256(config_path.read_bytes()).digest())
    checkpoint = checkpoint_dir / f"{config_key.hexdigest()}.json"
    lock_path = checkpoint.with_suffix(".sqlite3")

    # This separate lock leaves task writes available and is released by the OS
    # even when the CLI is terminated mid-request.
    with closing(sqlite3.connect(lock_path, timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise ValueError("this HTTP status check is already running") from None

        interrupted = None
        if checkpoint.exists():
            run_id = checkpoint.read_text(encoding="utf-8")
            if len(run_id) != 32 or any(char not in "0123456789abcdef" for char in run_id):
                raise ValueError("invalid HTTP status checkpoint")
            interrupted = root / "runs" / run_id
        if resume_dir is not None and resume_dir.resolve() != interrupted:
            return run_assessment(config_path, config, summary, resume_dir=resume_dir)
        result = run_assessment(config_path, config, summary, resume_dir=interrupted,
                                http_status_checkpoint=checkpoint)
        checkpoint.unlink(missing_ok=True)
        return result


def run_assessment(config_path: Path, config: dict, summary: dict, *,
                   transport=None, response_filter=None, model_provider=None,
                   resume_dir: Path | None = None,
                   http_status_checkpoint: Path | None = None) -> dict:
    """Execute a new task and persist its graph, actions and filtered evidence."""
    run_clock = RunClock()
    if isinstance(summary["target"], dict):
        raise TypeError("HTTP assessment requires a URL target")
    constraints = goal_constraints(config)
    http_rules, query_variants = http_scope_options(config)
    planner_mode = summary.get("planner", "state_based")
    expected_http_status = goal_expected_http_status(config, planner_mode)
    if http_status_checkpoint is not None and (
        expected_http_status is None or summary.get("execution_profile") != "read_only_first"
        or summary["scope"]["destructive_actions"] or model_provider is not None
    ):
        raise ValueError("automatic recovery requires a read-only HTTP status check")
    if constraints and planner_mode != "llm":
        raise ValueError("goal.constraints require an LLM planner")
    goals = config.get("goal", {}).get("goals", [])
    if (not isinstance(goals, list) or any(
            not isinstance(goal, str) or not goal.strip() for goal in goals
    ) or len(set(goals)) != len(goals)):
        raise ValueError("goal.goals must be a list of distinct nonempty strings")
    objectives = config.get("goal", {}).get("objectives")
    if objectives is not None and (not isinstance(objectives, list)
                                   or any(not isinstance(item, dict) for item in objectives)):
        raise ValueError("goal.objectives must be a list of objects aligned with goal.goals")
    runtime = config["runtime"]
    runtime_config = resolve_runtime_configuration(config)
    verification_mode = summary.get("verification_mode") or resolve_verification_mode(config)
    if verification_mode == "enforced":
        raise ValueError(
            "verification.mode=enforced requires the VerificationAgent to be connected"
        )
    stall_rounds = runtime_config.stall_rounds
    # Emergency ceiling for runs without a step count. It is a safety setting, reported as safety_step_limit,
    # and never the normal way a run ends.
    safety_step_ceiling = runtime_config.safety_step_ceiling
    schedule_weights = runtime.get("schedule_weights")
    if schedule_weights is not None and (not isinstance(schedule_weights, dict) or any(
            type(value) not in (int, float) for value in schedule_weights.values())):
        raise ValueError("runtime.schedule_weights must map weight names to numbers")
    worker_count = runtime_config.worker_count
    coalesce = runtime_config.planner_coalesce_seconds
    if (type(coalesce) not in (int, float) or not isfinite(coalesce)
            or not 0 <= coalesce <= 1):
        raise ValueError("runtime.planner_coalesce_seconds must be between 0 and 1")
    heartbeat = runtime_config.planner_heartbeat_seconds
    if (type(heartbeat) not in (int, float) or not isfinite(heartbeat)
            or heartbeat < 0):
        raise ValueError("Planner heartbeat 간격은 0 이상 유한한 숫자여야 합니다")
    resident = runtime.get("resident_planner", False)
    if type(resident) is not bool:
        raise ValueError("runtime.resident_planner는 참 또는 거짓이어야 합니다")
    if resident and heartbeat <= 0:
        raise ValueError("상주 Planner에는 양수 heartbeat 간격이 필요합니다")
    root = Path(runtime.get("artifact_dir") or ".run_results")
    scope_fields = summary["scope"]
    capability_only = capability_only_http_write_enabled(config)
    scope = ActionScope(
        allowed_hosts=tuple(scope_fields["hosts"]),
        allowed_protocols=tuple(scope_fields["protocols"]),
        allowed_ports=tuple(scope_fields["ports"]),
        destructive_actions=True if capability_only else scope_fields["destructive_actions"],
        http_rules=http_rules,
        allow_read_query_value_variants=query_variants,
        operator_include_urls=tuple(config.get("scope", {}).get("operator_include_urls", [])),
        operator_exclude_urls=tuple(config.get("scope", {}).get("operator_exclude_urls", [])),
        operator_forbidden=tuple(config.get("scope", {}).get("operator_forbidden", [])),
        allowed_container_ids=tuple(config.get("scope", {}).get("allowed_container_ids", [])),
        enforce_roe=False if capability_only else True,
        impact_policy=None if capability_only else resolve_impact_policy(config),
    )
    response_filter = _response_filter_for_run(config, config_path, response_filter)
    review_response = review_planner_response_enabled(config)
    if review_response and (planner_mode != "llm" or not isinstance(response_filter, RoeRsResponseFilter)):
        raise ValueError("policy.review_planner_response requires an LLM planner and enabled roe_rs")
    session_manager = HttpSessionManager()
    if transport is None:
        transport = RequestsHttpTransport(
            timeout_seconds=float(runtime_config.request_timeout_seconds),
            session_manager=session_manager,
        )
    # With gateway.enabled every request carries its action id and the Gateway control header (see docs/architecture/GATEWAY_CORRELATION_CONTRACT.md).
    transport = wrap_gateway_transport(config, transport)
    control_file_env = os.environ.get("TEMPERA_CONTROL_FILE")
    control_channel = RunControlChannel(Path(control_file_env)) if control_file_env else None
    if planner_mode == "llm" and model_provider is None:
        load_dotenv()
        planner_config = config.get("planner", {})
        primary_profile = {"provider": summary["provider"], "model": summary["model"],
                           "base_url": planner_config.get("base_url")}
        fallback_profiles = planner_config.get("fallbacks", ())
        if fallback_profiles and (not isinstance(fallback_profiles, list)
                                  or len(fallback_profiles) > 3):
            raise ValueError("planner.fallbacks must contain at most 3 profiles")
        model_provider = build_planner_provider_chain(primary_profile, fallback_profiles or ())
    if control_channel is not None and model_provider is not None:
        setattr(model_provider, "control", control_channel)
    # Every model call outside the planner (reviewers, approval judge, response screener) is metered into one log.
    usage_log = UsageLog(budget=summary.get("run_token_budget"))
    budgeted_provider = (BudgetedProvider(
                            model_provider, usage_log,
                            max_output_tokens=summary.get("max_tokens"),
                            temperature=summary.get("temperature"),
                            seed=summary.get("seed"),
                        )
                         if model_provider is not None else None)
    metered = (lambda agent: MeteredProvider(budgeted_provider, usage_log, agent)) \
        if budgeted_provider is not None else None
    screener = getattr(response_filter, "model_client", None)
    if screener is not None:
        screener.usage_log = usage_log
    response_policy = (
        PlannerResponseReviewer(metered("response_reviewer"), response_filter.roe_text) if review_response else None
    )
    if resume_dir is None:
        run_dir = root / "runs" / (requested_run_id(config) or uuid4().hex)
        run_dir.mkdir(parents=True, exist_ok=False)
        store = TaskStore(run_dir / _DATABASE)
        task_id = store.create(
            summary.get("task_description") or f"HTTP assessment of {summary['target']}",
            summary["goal"],
            timeout_seconds=_resolved_max_run_seconds(runtime),
        )
        store.admit(task_id, ready=True)
        store.bootstrap(task_id, goals=goals, constraints=constraints, objectives=objectives)
        metadata = {
            "config_path": str(config_path.resolve()),
            "config_sha256": sha256(config_path.read_bytes()).hexdigest()
            if config_path.is_file() else None,
            "task_id": task_id,
            "verification_mode": verification_mode,
        }
        metadata.update(run_identity(config))
        if summary.get("template_id") is not None:
            metadata["template_snapshot"] = {
                "id": summary["template_id"],
                "description": summary["task_description"],
                "goal": summary["goal"],
            }
        _replace_text(run_dir / "run.json", json.dumps(metadata, indent=2))
        if http_status_checkpoint is not None:
            _replace_text(http_status_checkpoint, run_dir.name)
    else:
        run_dir = Path(resume_dir)
        metadata = load_assessment_config_ref(run_dir)
        if (config_path.resolve() != Path(metadata["config_path"])
                or not config_path.is_file()
                or sha256(config_path.read_bytes()).hexdigest() != metadata["config_sha256"]):
            raise ValueError("assessment config changed; refusing to resume")
        store = TaskStore(run_dir / _DATABASE)
        if summary.get("continuation_instruction"):
            task_id = store.create(
                summary.get("task_description") or f"HTTP assessment of {summary['target']}",
                summary["goal"],
                timeout_seconds=_resolved_max_run_seconds(runtime),
            )
            store.admit(task_id, ready=True, limit_enabled=False)
            store.bootstrap(task_id, goals=goals, constraints=constraints, objectives=objectives)
            metadata["task_id"] = task_id
            _replace_text(run_dir / "run.json", json.dumps(metadata, indent=2))
        else:
            task_id = metadata["task_id"]
        if http_status_checkpoint is not None:
            store.recover_http_observation(
                task_id, http_get_intent(summary["target"], INITIAL_HTTP_OBSERVATION),
            )
        elif not summary.get("continuation_instruction"):
            store.recover_running(task_id)
    assets = AssetStore(store)
    target_asset = assets.upsert("endpoint", summary["target"])
    assets.link(task_id, target_asset, summary="Configured assessment target")
    target_host = urlsplit(summary["target"]).hostname or ""
    try:
        target_ip = str(ip_address(target_host))
    except ValueError:
        target_ip = ""
    assets.add_auto_scope(
        task_id, "endpoint", raw_url=summary["target"], ip=target_ip,
    )
    approval_gate = None if capability_only else _build_approval_gate(config, run_dir)
    if approval_gate is not None and getattr(approval_gate, "judge", None) is not None:
        approval_gate.judge.usage_log = usage_log
    session_state_key = os.environ.get("TEMPERA_SESSION_STATE_KEY", "").strip()
    session_state_path = Path(os.environ.get("TEMPERA_SESSION_STATE_PATH", str(run_dir / "session-state.enc")))
    if session_state_key:
        try:
            session_manager.restore_encrypted(session_state_path, session_state_key)
        except ValueError:
            # A missing/rotated host key must not turn a resumable Run into a crash;
            # the next authenticated step will report the lost session explicitly.
            pass
    boundary = ActionBoundary(
        store, scope, response_filter, transport,
        approval_gate=approval_gate,
        capability_only=capability_only,
        wire_audit_path=run_dir / "write-wire-audit.jsonl",
    )
    evidence = EvidenceStore(run_dir / "evidence", store)
    worker_observations: list[dict[str, object]] = []
    worker_observation_lock = Lock()
    dispatcher = WorkerToolDispatcher(
        store, boundary, evidence, task_id,
        artifact_reader=DiagnosticArtifactReader(run_dir),
        artifact_store=DiagnosticArtifactStore(run_dir),
        capability_only=capability_only,
        prior_observations=lambda: _snapshot(worker_observations, worker_observation_lock),
    )

    planner = AssessmentPlanner(summary["target"], scope, evidence, budgeted_provider,
                                artifact_directory=run_dir, expected_http_status=expected_http_status,
                                response_policy=response_policy,
                                unbounded_tokens=bool(config.get("unbounded_token_budget", False)),
                                capability_only=capability_only,
                                context_compaction_trigger_chars=runtime_config.context_compaction_trigger_chars,
                                required_active_test_methods=tuple(
                                    config.get("required_active_test_methods") or ()))
    roe_snapshot = config.get("roe_policy_snapshot")
    if not isinstance(roe_snapshot, dict):
        roe_snapshot = {}
    planner_inner = planner

    def structured_planner(state):
        plan = planner_inner(state)
        # What the validator refused in this call: the Coordinator uses it to tell a steer that was planned from one refused.
        structured_planner.refusals = list(getattr(planner_inner, "refusals", None) or ())
        # Proposals refused as outside the operator-approved scope: the Coordinator records them against the task.
        structured_planner.scope_refusals = list(getattr(planner_inner, "scope_refusals", None) or ())
        structured_planner.capability_refusals = list(getattr(planner_inner, "capability_refusals", None) or ())
        if not isinstance(plan, PlanResult) or not plan.intents:
            return plan
        intents = tuple(
            replace(
                intent,
                asset_scope=intent.asset_scope or (summary["target"],),
                required_evidence=intent.required_evidence or ("worker_observation",),
                completion_conditions=intent.completion_conditions or ("independent observation persisted",),
                roe_snapshot=intent.roe_snapshot or roe_snapshot,
            )
            for intent in plan.intents
        )
        return replace(plan, intents=intents)
    constraint_reviewer = WorkerConstraintReviewer(metered("worker_constraints") if metered else model_provider)
    worker_task_assets = assets.task_assets(task_id)
    shadow_results = []
    shadow_verifier = None
    semantic_usage = SemanticUsage()
    verification_config = config.get("verification") or {}
    verification_agent = VerificationAgent(
        provider=metered("verification") if metered else None,
        semantic_conditions=verification_config.get("intent_semantic") is True,
        # The stored, ROE-RS-filtered response text, as Strategy is shown it; never the raw response, never the target.
        excerpt=lambda digest: evidence.read(digest)[:1024].decode("utf-8", errors="replace"),
        # The response metadata object ActionBoundary released (header-policy view of the headers, body_state).
        response_meta=lambda digest: json.loads(evidence.read(digest)),
    )
    if verification_mode == "shadow":
        gateway_events_file = config.get("verification", {}).get("gateway_events_file")
        if gateway_events_file:
            gateway_events_file = Path(gateway_events_file)
            if not gateway_events_file.is_absolute():
                gateway_events_file = config_path.resolve().parent / gateway_events_file
            reader = GatewayEvidenceReader(evidence, gateway_events_file, run_id=run_dir.name)
        else:
            reader = TaskEvidenceReader(evidence)
        shadow_verifier = RuleBasedVerifier(reader)
        if verification_config.get("finding_semantic") is True and metered is not None:
            # Semantic stage for findings the rules leave inconclusive. It runs only after the evidence gates
            # (integrity, independent provenance, correlation) pass, can only add VERIFIED to a shadow record, and
            # never changes a Finding's stored status: shadow results are reports, not decisions.
            shadow_verifier = HybridVerifier(shadow_verifier, reader, metered("verification"), semantic_usage)
        verification_agent.finding_verifier = shadow_verifier

    def record_shadow(finding, verdict):
        shadow_results.append({
            "legacy_status": "confirmed",
            "finding": {
                "source_intent_id": finding.source_intent_id,
                "task_id": finding.task_id,
                "name": finding.name,
                "severity": finding.severity,
                "summary": finding.summary,
                "endpoint_key": finding.endpoint_key,
                "cwe_id": finding.cwe_id,
                "cvss_vector": finding.cvss_vector,
                "cvss_rationale": finding.cvss_rationale,
                "evidence_refs": [digest for digest, _role in finding.evidence],
                "fact_ids": list(finding.fact_ids),
                # The Agent's own claim, kept so the same Run can be re-verified against sealed Gateway evidence afterwards.
                "claim": ({"claim_type": finding.claim_spec.claim_type,
                           "evidence_refs": list(finding.claim_spec.evidence_refs),
                           "parameters": dict(finding.claim_spec.parameters)}
                          if finding.claim_spec is not None else None),
            },
            "verdict": verdict.to_dict() if verdict is not None else None,
            "error": None if verdict is not None else "shadow verifier failed",
        })

    def _record_session_access_relation(intent: dict, tool_result, target_value: str | None) -> None:
        """A session/credential captured at one endpoint was used to reach another: record it as an
        asset_edges relation (relation='enables_access_to'), live, so the next Planner turn can see
        a path is already open instead of only learning it from the final report. Advisory only: it
        reads an already-executed, already-filtered observation and never grants or widens access."""
        if not target_value or getattr(tool_result, "status", None) != "filtered":
            return
        status_code = getattr(tool_result, "status_code", None)
        if type(status_code) is not int or not 200 <= status_code < 300:
            return
        try:
            session_ref = json.loads(intent.get("text") or "").get("session_ref")
        except (TypeError, ValueError, AttributeError):
            return
        if not isinstance(session_ref, str) or not session_ref:
            return
        origin = session_manager.origin_of(session_ref)
        if origin is None:
            return
        try:
            target_parts = urlsplit(target_value)
            target_port = target_parts.port or (443 if target_parts.scheme == "https" else 80)
            target_tuple = (target_parts.scheme, (target_parts.hostname or "").lower(), target_port)
        except ValueError:
            return
        if target_tuple == origin or not target_parts.hostname:
            return  # Same endpoint the session was already bound to: not a pivot.
        try:
            origin_asset = assets.upsert("endpoint", f"{origin[0]}://{origin[1]}:{origin[2]}/")
            assets.link(task_id, origin_asset, source="worker", summary="Session/credential captured here")
            target_asset_id = assets.upsert("endpoint", target_value)
            assets.link(task_id, target_asset_id, source="worker", summary="Reached with that session")
            assets.link_relation(task_id, origin_asset, "enables_access_to", target_asset_id)
        except ValueError:
            pass  # Best-effort graph enrichment; never fail the observation over it.

    def record_worker_observation(intent: dict, tool_result, context: dict,
                                  *, worker_id: str | None = None, outcome: str | None = None,
                                  observation_status: str | None = None,
                                  source: str | None = None,
                                  detail: str | None = None,
                                  target: str | None = None) -> WorkerObservation:
        with worker_observation_lock:
            observation_id = f"obs-{run_dir.name}-{intent.get('id')}-{len(worker_observations) + 1}"
            attempt = sum(1 for item in worker_observations if item.get("intent_id") == intent.get("id")) + 1
            intent_ref = intent.get("intent_id")
            target_value = target
            write_action = getattr(tool_result, "write_action", None)
            attempt_history = []
            if target_value and write_action is not None:
                for prior in worker_observations:
                    if (prior.get("target") == target_value
                            and prior.get("write_action") == write_action):
                        attempt_history.append({
                            "field_set": list(prior.get("request_field_set") or ()),
                            "response_status": prior.get("status_code"),
                            "response_summary": prior.get("response_summary", ""),
                        })
                attempt_history.append({
                    "field_set": list(getattr(tool_result, "request_field_set", ()) or ()),
                    "response_status": getattr(tool_result, "status_code", None),
                    "response_summary": getattr(tool_result, "response_summary", ""),
                })
            observation = WorkerObservation(
                observation_id=observation_id,
                task_id=task_id,
                intent_id=intent.get("id"),
                tool=getattr(tool_result, "tool", "worker_constraint"),
                target=target_value,
                methodology_id=getattr(tool_result, "methodology_id", None),
                methodology_version=getattr(tool_result, "methodology_version", None),
                source=source or getattr(tool_result, "source", "worker"),
                outcome=outcome or getattr(tool_result, "outcome", "unknown"),
                observation_status=observation_status or getattr(
                    tool_result, "observation_status", "unknown"
                ),
                evidence_sha256=getattr(tool_result, "evidence_sha256", None),
                status_code=getattr(tool_result, "status_code", None),
                action_id=getattr(tool_result, "action_id", None),
                detail=detail if detail is not None else getattr(tool_result, "detail", None),
                safe_proof=getattr(tool_result, "safe_proof", None),
                boundary_status=getattr(tool_result, "status", None),
                policy_ref=getattr(tool_result, "policy_ref", None),
                policy_reason=getattr(tool_result, "policy_reason", None),
                response_source=getattr(tool_result, "response_source", None),
                communication_status=getattr(tool_result, "communication_status", None),
                filter_status=getattr(tool_result, "filter_status", None),
                response_meta_sha256=getattr(tool_result, "response_meta_sha256", None),
                observed_scripts=tuple(getattr(tool_result, "observed_scripts", ()) or ()),
                observed_action=getattr(tool_result, "observed_action", None),
                observed_fields=tuple(getattr(tool_result, "observed_fields", ()) or ()),
                observed_role_fields=tuple(getattr(tool_result, "observed_role_fields", ()) or ()),
                write_action=write_action,
                request_field_set=tuple(getattr(tool_result, "request_field_set", ()) or ()),
                response_summary=getattr(tool_result, "response_summary", ""),
                attempt_history=tuple(attempt_history),
                attempt_history_hint=(
                    "This endpoint/action combination has already been attempted; use a different field set unless retrying is intentional."
                    if len(attempt_history) > 1 else None
                ),
                document_structure=getattr(tool_result, "document_structure", None),
                run_id=run_dir.name,
                objective_id=intent.get("objective_id"),
                intent_ref=intent_ref,
                worker_id=worker_id,
                attempt_id=f"{intent_ref or intent.get('id')}#a{attempt}",
                context={
                    "task_assets": context.get("task_assets", []),
                    "scope": context.get("scope", {}),
                    "prior_fact_ids": context.get("prior_fact_ids", []),
                },
            )
            observation_record = observation.to_dict()
            worker_observations.append(observation_record)
            _append_live_observation(
                run_dir / "worker-observations.jsonl",
                observation_record,
                known_secrets=session_manager.secret_values(),
            )
            _record_session_access_relation(intent, tool_result, target_value)
            return observation

    completion_judgements: list[dict[str, object]] = []

    def completion_verified(state: dict, intent: dict, worker_result: WorkerResult):
        """The Verification Agent judges the intent's own stored observations; the Worker's "done" is only an input."""
        if worker_result.state != "done":
            return True
        stored_action = any(
            action.get("intent_id") == intent.get("id")
            and action.get("status") in {"filtered", "filter_bypassed"}
            for action in state.get("actions", ())
        )
        with worker_observation_lock:
            observations = [dict(item) for item in worker_observations]
        report = verification_agent.verify_intent(
            intent, observations, worker_done=True,
            worker_produced_output=bool(worker_result.facts or worker_result.findings or worker_result.proofs),
            stored_action=stored_action,
            semantic_cache=_SemanticCache(store, task_id, intent["id"]),
        )
        with worker_observation_lock:
            completion_judgements.append({**report.to_dict(), "run_id": run_dir.name,
                                          "objective_id": intent.get("objective_id"),
                                          "intent_ref": intent.get("intent_id")})
        return report

    def goal_claim_verified(state: dict, goal_id: int, evidence_id: int) -> dict:
        """The Verification Agent judges a `prove_goal` claim from stored observations (and their filtered excerpts,
        which Strategy has already been shown); it never contacts the target."""
        if config.get("exhaustive_assessment"):
            intents = {item.get("id"): item for item in state.get("intents", ())}
            endpoints, active_methods = set(), set()
            for action in state.get("actions", ()):
                if action.get("status") not in {"filtered", "filter_bypassed"}:
                    continue
                intent = intents.get(action.get("intent_id")) or {}
                try:
                    method, url, _ = parse_http_read_intent(intent.get("text"))
                except (TypeError, ValueError):
                    continue
                endpoints.add(url)
                if method in {"POST", "PUT", "PATCH", "DELETE"}:
                    active_methods.add(method)
            minimum = config.get("minimum_endpoints")
            if isinstance(minimum, int) and len(endpoints) < minimum:
                return {"verdict": "refused", "reason": "minimum_endpoint_count",
                        "missing": [f"minimum_endpoints:{minimum}", f"observed_endpoints:{len(endpoints)}"]}
            if config.get("require_active_test_probes") and not active_methods:
                return {"verdict": "refused", "reason": "active_test_probe_required",
                        "missing": ["POST|PUT|PATCH probe"]}
            required_methods = {
                method for method in (config.get("required_active_test_methods") or ())
                if method in {"POST", "PUT", "PATCH"}
            }
            missing_methods = sorted(required_methods - active_methods)
            if missing_methods:
                return {"verdict": "refused", "reason": "active_test_methods_required",
                        "missing": missing_methods}
        report = verification_agent.verify_goal_claim(
            state, goal_id, evidence_id,
            excerpt=lambda digest: evidence.read(digest)[:2048].decode("utf-8", errors="replace"),
            cache=_SemanticCache(store, task_id, goal_id))
        # A semantic judge cannot turn a failed completion operation into a successful goal claim.
        # 400 is intentionally narrow: 404 can be valid evidence for a negative assessment.
        cited_http_failed = any(item.get("status_code") == 400 for item in report.get("evidence", ()))
        if (report.get("verdict") == "verified"
                and (cited_http_failed or latest_http_status(state, goal_id, evidence_id) == 400)):
            return {**report, "verdict": "refused", "reason": "latest_http_request_failed",
                    "missing": ["latest HTTP observation returned status 400"]}
        return report

    def roe_eligibility(intent: dict) -> str | None:
        """ROE is a hard constraint on assignment: an intent outside the declared scope is blocked, never scored."""
        try:
            method, url, _purpose = parse_http_read_intent(intent["text"])
        except (KeyError, ValueError):
            try:
                method, url, _purpose, _body_kind, _body = parse_http_write_intent(intent["text"])
            except (KeyError, ValueError):
                return None        # an artifact read touches no target
        try:
            planner_inner._check_url(url, method=method)
        except Exception:  # noqa: BLE001 - any scope refusal blocks the assignment
            return "outside_declared_scope"
        return None

    def admit_followups(state: dict, intent: dict, report) -> tuple:
        """Orchestrator admission of the extra verification a refusal asked for. It still needs a Worker slot,
        the eligibility check and ActionBoundary, so the Verification Agent gains no way to reach the target."""
        admitted = []
        for request in report.request_more:
            if request.kind != "http_get" or not request.url:
                continue
            try:
                planner_inner._check_url(request.url, method=request.method)
            except Exception:  # noqa: BLE001
                continue
            action = HttpAction(request.method, request.url, "Verification follow-up")
            if store.has_action_attempt(task_id, _attempt_key(action, scope)):
                continue           # an identical action is never repeated
            contract_id = intent.get("intent_id") or str(intent.get("id"))
            admitted.append(IntentRequest(
                http_read_intent(request.url, "Verification follow-up: " + request.reason[:120], request.method),
                intent_id=f"{contract_id}-verify",
                asset_scope=tuple(intent.get("asset_scope") or (request.url,)),
                methodology_id=intent.get("methodology_id"),
                methodology_version=intent.get("methodology_version"),
                completion_conditions=tuple(intent.get("completion_conditions") or ()),
                required_evidence=tuple(intent.get("required_evidence") or ()),
                roe_snapshot=intent.get("roe_snapshot") or None,
                resource_constraints=tuple(intent.get("resource_constraints") or ()),
                plan_version=intent.get("plan_version") or "1",
                objective_id=intent.get("objective_id"),
                covers=tuple(intent.get("covers") or ()),
            ))
        return tuple(admitted)

    pentest = PentestAgent(
        task_id=task_id, dispatcher=dispatcher, constraint_reviewer=constraint_reviewer, scope=scope,
        task_assets=worker_task_assets, record_observation=record_worker_observation,
        prior_observations=lambda: _snapshot(worker_observations, worker_observation_lock),
        capability_only=capability_only,
        persist_context=FreshContextStore(run_dir).write,
    )
    work = pentest.execute

    worker_spans: list[dict[str, object]] = []

    def timed_work(state: dict, intent: dict, context: WorkerContext | None = None) -> WorkerResult:
        """Record when each Worker slot really started and ended an intent; nothing is inferred afterwards."""
        span = {"worker": getattr(context, "owner", None), "intent_id": intent.get("intent_id", intent.get("id")),
                "task_node_id": intent.get("id"),
                "started_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "ended_at": None,
                "result_state": None}
        with worker_observation_lock:
            worker_spans.append(span)
        try:
            outcome = work(state, intent, context)
            span["result_state"] = outcome.state
            return outcome
        except BaseException:
            span["result_state"] = "error"
            raise
        finally:
            span["ended_at"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")

    failure = None
    failure_code = None
    coordinator = TaskCoordinator(
        store, structured_planner, timed_work, planner_coalesce_seconds=coalesce,
        planner_heartbeat_seconds=heartbeat,
        finding_recorder=FindingRecorder(evidence),
        finding_verifier=verification_agent if shadow_verifier is not None else None,
        verification_observer=record_shadow if shadow_verifier is not None else None,
        intent_completion_verifier=completion_verified,
        followup_admitter=admit_followups,
        eligibility=roe_eligibility,
        budget_gate=lambda: bool(usage_log.budget_state().get("exhausted")),
        schedule_weights=schedule_weights,
        stall_rounds=stall_rounds,
        semantic_failure_limit=runtime_config.semantic_failure_limit,
        capability_only=capability_only,
        exhaustive_assessment=bool(config.get("exhaustive_assessment", False)),
        closing_round=any(o.get('coverage') for o in (objectives or ()) if isinstance(o, dict)),
        # Model-led claims are judged. The model-free HTTP-status mode proves only by its own deterministic match.
        goal_claim_verifier=goal_claim_verified if planner_inner.model is not None else None,
        control=control_channel,
    )
    try:
        status = coordinator.run(
            task_id, max_steps=summary.get("max_steps"), worker_count=worker_count,
            resident=resident,
            adaptive_steps=summary.get("execution_profile") == "autonomous",
            max_steps_ceiling=safety_step_ceiling,
            unbounded_steps=summary.get("unbounded_steps", False),
            max_planner_calls=summary.get("max_planner_calls"),
        )
    except ValueError as exc:
        failure = str(exc)
        if isinstance(exc, AssessmentPlannerError):
            failure_code = exc.code
        if usage_log.budget_state().get("exhausted"):
            failure = "run token budget exhausted"
            failure_code = "token_budget_exhausted"
        store.set_terminal(task_id, "failed")
        status = "failed"
    finally:
        if control_channel is not None:
            control_channel.close()
        if session_state_key:
            try:
                session_manager.save_encrypted(session_state_path, session_state_key)
            except (OSError, ValueError):
                pass
        session_manager.close()
    # This session is over unless the operator paused it: open goals are reported as concluded (inconclusive /
    # policy_limited with a reason), not as work in progress. The task itself stays resumable.
    state = store.show(task_id, concluded=status != "paused")
    intents = {intent["id"]: intent for intent in state["intents"]}
    for action in state["actions"]:
        if action["status"] not in ("filtered", "filter_bypassed"):
            continue
        try:
            _, url, _ = parse_http_read_intent(intents[action["intent_id"]]["text"])
        except ValueError:
            _, url, _, _, _ = parse_http_write_intent(intents[action["intent_id"]]["text"])
        asset_id = assets.upsert("endpoint", url)
        summary_text = ("ROE-RS bypassed HTTP observation"
                        if action["status"] == "filter_bypassed"
                        else "Filtered HTTP observation")
        assets.link(task_id, asset_id, source="worker", summary=summary_text)
        for edge in state["edges"]:
            if edge["source"] == action["intent_id"] and edge["relation"] == "yields":
                assets.anchor(task_id, edge["target"], asset_id)
    for intent in state["intents"]:
        try:
            parse_artifact_read_intent(intent["text"])
        except ValueError:
            continue
        for edge in state["edges"]:
            if edge["source"] == intent["id"] and edge["relation"] == "yields":
                assets.anchor(task_id, edge["target"], target_asset)
    goal_met = bool(state["goals"]) and all(
        goal["state"] == "met" for goal in state["goals"]
    )
    termination_reason = {
        # `done` with a goal not met means every goal was closed and at least one was abandoned by the operator.
        "done": "goal_completed" if goal_met else "goal_abandoned",
        "waiting": "no_executable_intent",
        "no_executable_intent": "no_executable_intent",
        "stalled": "stalled",
        "step_limit": "step_limit",
        "safety_step_limit": "safety_step_limit",
        "timeout": "time_limit",
        "paused": "operator_paused",
        # A failed run always says why: the planner/provider error code, else a generic execution failure.
        "failed": failure_code or "execution_failed",
    }.get(status)
    if termination_reason == "stalled" and coordinator.progress.ever_progressed and not goal_met:
        # Real work was done and then stopped producing anything new: report it as partial, not as a failure.
        termination_reason = "partial_complete"
    if (termination_reason in {"no_executable_intent", "stalled"}
            and any(item.get("outcome") in {"policy_blocked", "policy_restricted"}
                    for item in worker_observations)):
        termination_reason = "policy_blocked"
    if goal_met and termination_reason in {"no_executable_intent", "stalled", "partial_complete", "policy_blocked"}:
        # The loop stopped for lack of new work, and the final plan's verified claim then met every goal: the customer
        # outcome decides the reason (a Run once said "policy_blocked" with its goal met).
        termination_reason = "goal_completed"
    # A response screener failure is deliberately fail-closed: the raw body is
    # discarded and the action remains unusable as evidence. Report that
    # bounded outcome explicitly instead of mislabelling a run as a generic
    # execution failure (or pretending the request was never made).
    filter_failed_actions = [item for item in state["actions"]
                             if item.get("status") == "filter_failed"]
    if filter_failed_actions and not goal_met:
        termination_reason = "policy_limited"
    result = {
        "engine": "tempera.agent",
        "task_id": task_id,
        "status": status,
        "verification_mode": verification_mode,
        "worker_count": worker_count,
        "error": failure,
        "goal_met": goal_met,
        "run_dir": str(run_dir),
        "report": str(publish(run_dir, task_id)),
        "state": str(run_dir / "report.json"),
        "actions": state["actions"],
        "assets": assets.task_assets(task_id),
        "facts": [fact["text"] for fact in state["facts"] if fact["state"] == "confirmed"],
        "findings": evidence.list_findings(task_id),
        "open_goals": [goal["text"] for goal in state["goals"] if goal["state"] == "open"],
        # Execution status and customer outcome are separate: a Run can end
        # cleanly with an inconclusive or partially_met Objective.
        "goal_states": [{"id": goal["id"], "text": goal["text"], "state": goal.get("assessment_state"),
                         "reason": goal.get("assessment_reason"),
                         # What kept it from being established: policy / product_capability / execution_error /
                         # insufficient_observation (separate from the state, which keeps its existing vocabulary).
                         "basis": goal.get("assessment_basis"), "limits": goal.get("assessment_limits", [])}
                        for goal in state["goals"]],
        # Every completion claim and how it was judged (verified / refused / unverified), accepted or not.
        "goal_claims": coordinator.goal_claims,
        # Verification model calls per judgement kind (intent conditions, intent coverage, goal), with finish_reason and
        # outcome (ok / output_truncated / empty_output / invalid_json / missing_fields / provider_error).
        "verification_calls": verification_agent.call_summary(),
        "worker_observations": worker_observations,
        "attack_chain": [
            {
                "intent_id": intent.get("intent_id") or intent.get("id"),
                "node_id": intent.get("id"),
                "state": intent.get("state"),
                "phase": intent.get("attack_phase") or "analysis",
                "preconditions": {
                    "depends_on": list(intent.get("depends_on") or ()),
                    "asset_scope": list(intent.get("asset_scope") or ()),
                    "required_evidence": list(intent.get("required_evidence") or ()),
                    "completion_conditions": list(intent.get("completion_conditions") or ()),
                },
                "result": {
                    "reason": intent.get("status_reason"),
                    "evidence_refs": [
                        item.get("evidence_sha256")
                        for item in worker_observations
                        if item.get("intent_id") == intent.get("id") and item.get("evidence_sha256")
                    ],
                    "observations": [
                        {"outcome": item.get("outcome"), "status": item.get("observation_status"),
                         "status_code": item.get("status_code")}
                        for item in worker_observations
                        if item.get("intent_id") == intent.get("id")
                    ],
                },
            }
            for intent in state["intents"]
        ],
        "specialists": assignments(state["intents"]),
        "completion_judgements": completion_judgements,
        "objectives": state.get("objectives", []),
        "scheduling": state.get("scheduling", []),
        "resource_leases": state.get("resource_leases", []),
        "progress": {"stall_rounds": stall_rounds, "events": coordinator.progress.events,
                     "ever_progressed": coordinator.progress.ever_progressed},
        "verification_followups": coordinator.followup_log,
        "empty_plan_nudges": coordinator.empty_plan_log,
        "finding_rejections": coordinator.finding_rejections,
        "closing_round": coordinator.closing_log,
        "capability_contract": contract_for_run(capability_only=capability_only),
        "agent_roles": {"strategy": "AssessmentPlanner", "pentest": "PentestAgent",
                        "verification": "VerificationAgent",
                        "orchestrator": "TaskCoordinator (deterministic)"},
        "worker_spans": worker_spans,
        "execution_steps": dict(coordinator.execution_metrics),
        "intents": state["intents"],
        "termination_reason": termination_reason,
        "scheduler": {
            "worker_count": worker_count,
            "active_intents": [intent["id"] for intent in state["intents"] if intent["state"] == "running"],
            "dependency_blocked_intents": [intent.get("intent_id", intent["id"]) for intent in state["intents"]
                                            if str(intent.get("status_reason") or "").startswith("dependency")],
        },
    }
    result["attack_chain_success"] = bool(goal_met and result["attack_chain"])
    result["knowledge_graph"] = build_run_graph(
        assets=result["assets"], attack_chain=result["attack_chain"], observations=worker_observations)
    result["ranked_attack_chains"] = plan_attack_chains(
        result["knowledge_graph"], objectives=state.get("objectives", ()))
    result["suggested_objectives"] = suggest_objectives_from_chains(
        result["ranked_attack_chains"],
        existing={item.get("objective_id") for item in state.get("objectives", ())},
    )
    result["attack_chain_metrics"] = score_attack_chains([result])
    if failure_code == "token_budget_exhausted":
        result["termination_reason"] = "token_budget_exhausted"
    if verification_mode == "shadow":
        verdict_counts = Counter(
            (item.get("verdict") or {}).get("verdict", "error")
            for item in shadow_results
        )
        shadow_metrics = {
            "total": len(shadow_results),
            "verified": verdict_counts.get("verified", 0),
            "refuted": verdict_counts.get("refuted", 0),
            "inconclusive": verdict_counts.get("inconclusive", 0),
            "inconclusive_rate": (
                verdict_counts.get("inconclusive", 0) / len(shadow_results)
                if shadow_results else None
            ),
            "precision": None,
            "recall": None,
            "llm_calls": semantic_usage.calls,
            "additional_target_requests": 0,
        }
        shadow_path = run_dir / "verification-shadow.json"
        _replace_text(shadow_path, json.dumps({
            "mode": "shadow",
            "metrics": shadow_metrics,
            "results": shadow_results,
        }, ensure_ascii=False, indent=2))
        result["verification_shadow"] = {
            "mode": "shadow",
            "artifact": "verification-shadow.json",
            "metrics": shadow_metrics,
            "results": shadow_results,
        }
    # Earlier sessions of a resumed Run come from its previous report.json; this session's calls get the next session number.
    earlier, earlier_unavailable = prior_calls(run_dir) if resume_dir is not None else ([], False)
    usage_calls = combine_sessions(earlier, getattr(planner, "usage_calls", ()), usage_log.calls)
    if usage_calls:
        result["usage"] = {
            **summarize(usage_calls, pricing=pricing_from_config(config),
                        budget=summary.get("run_token_budget"), resumed=resume_dir is not None,
                        prior_unavailable=earlier_unavailable, avoided=usage_log.avoided,
                        budget_state=usage_log.budget_state()),
            "calls": usage_calls,
        }
    result["capability"] = capability_summary(
        worker_observations, result.get("usage"), task_id=task_id,
        review_metrics=constraint_reviewer.metrics(),
    )
    result["timing"] = run_clock.stop()
    if failure_code is not None:
        result["error_code"] = failure_code
    if (run_dir / PLANNER_POLICY_AUDIT).is_file():
        result["planner_policy_audit"] = PLANNER_POLICY_AUDIT
    if status == "step_limit":
        result["intent_counts"] = dict(Counter(intent["state"] for intent in intents.values()))
    _persist_run_artifacts(run_dir, result)
    return result


def show_assessment(run_dir: Path, task_id: int | None = None) -> dict:
    directory = Path(run_dir)
    database = directory / _DATABASE
    if not database.is_file():
        raise ValueError("assessment task database not found")
    store = TaskStore(database, readonly=True)
    if task_id is None:
        with store._connect(write=False) as db:
            rows = db.execute("SELECT id FROM tasks ORDER BY id").fetchall()
        if len(rows) != 1:
            raise ValueError("specify --assessment-task to select a task")
        task_id = rows[0][0]
    result = store.show(task_id)
    result["assets"] = AssetStore(store).task_assets(task_id)
    return result


def load_assessment_config_ref(run_dir: Path) -> dict:
    directory = Path(run_dir)
    if not (directory / _DATABASE).is_file():
        raise ValueError("assessment task database not found")
    try:
        metadata = json.loads((directory / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("assessment run metadata is unavailable") from None
    if (not isinstance(metadata, dict)
            or not isinstance(metadata.get("config_path"), str)
            or not isinstance(metadata.get("config_sha256"), str)
            or type(metadata.get("task_id")) is not int
            or metadata["task_id"] < 1):
        raise ValueError("invalid assessment run metadata")
    return metadata
