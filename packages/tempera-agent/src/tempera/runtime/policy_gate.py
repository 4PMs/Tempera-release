"""Policy and evidence boundary for independently supplied, explicit proposals.

Product runs review local inputs; they do not construct planners or dispatch actions.
"""
from __future__ import annotations

import json
import math
import sys
import time
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlparse


from tempera.assessment.jobs import mission_record, parse_mission
from tempera.assessment.lifecycle import OperationLifecycle
from tempera.decision.models import DecisionOutcome, DecisionRecord
from tempera.evidence.action_audit_store import ActionAuditStore
from tempera.evidence.correlation import CorrelationAdapterRegistry
from tempera.evidence.evidence_store import EvidenceContext, EvidenceStore
from tempera.evidence.gateway_correlation import (
    STATUS_ERROR,
    GatewayCorrelationSummary,
    GatewayHttpCorrelationAdapter,
)
from tempera.evidence.redaction import redact, redact_text, redact_url
from tempera.runtime.config import (
    DEFAULT_RESPONSE_BODY_LIMIT,
    resolve_runtime_configuration,
    run_seconds_or_unbounded,
)
from tempera.executor.container_shell_executor import (
    ContainerShellExecutionResult,
    ContainerShellExecutor,
)
from tempera.executor.http_executor import (
    ANALYSIS_BODY_PREVIEW_LIMIT,
    HttpExecutionAuthorization,
    HttpExecutor,
)
from tempera.executor.http_session_manager import JsonResponseSecretExtraction
from tempera.executor.protocol import effect_attempted
from tempera.executor.request_budget import RequestBudget
from tempera.graph import (
    GraphStore,
    NodeType,
    RuntimeGraphRecorder,
    project_graph_to_agent_state,
)
from tempera.hitl.approval_store import ApprovalStore
from tempera.hitl.approval_workflow import (
    DECISION_APPROVED,
    ApprovalBinding,
    ApprovalRequest,
    ApprovalWorkflow,
)
from tempera.hitl.console_approval import ConsoleApproval
from tempera.planner.proposal_review import review_action_proposal
from tempera.policy.open_ended_summary import OpenEndedAssessmentSummary
from tempera.report.report_writer import render_report
from tempera.restraint.restraint_engine import RestraintEngine
from tempera.roe_rs.response_filter import build_response_filter
from tempera.router.execution_grant import ExecutionGrantIssuer
from tempera.executor.kali_tool_executor import KaliToolExecutor
from tempera.router.executor_router import (
    CONTAINER_EXECUTION_MODE,
    WEB_EXECUTION_MODE,
    ExecutorRouter,
)
from tempera.runtime.assessment_binding import (
    BoundDeadlineExceeded,
    OfflineDecision,
    OfflineDecisionClient,
    anonymous_session,
    bound_config,
    pinned_read,
)
from tempera.runtime.config import build_initial_state, generate_run_id, load_config, resolve_execution_profile
from tempera.scope.scope_guard import ScopeGuard
from tempera.state.agent_state import ActionProposal, AgentState
from tempera.state.operation import OperationPlan
from tempera.state.surface_expansion import endpoint_discovery_identity
from tempera.state.web_url import web_url_without_query_values
from tempera.validator.finding_validator import build_findings_from_evidence
from tempera.validator.kali_finding_extractor import build_findings_from_kali_output
from tempera.validator.shell_execution_observer import observe_shell_execution
from tempera.validator.simple_validator import SimpleValidator

DEFAULT_ARTIFACT_DIR = ".run_results"
DEFAULT_SCHEME_PORTS = {"http": 80, "https": 443}



class PolicyGate:
    """Own policy, evidence, and the legacy state/report shape, not work selection."""



    def __init__(self, config: dict[str, Any] | str, *,
                 operation_plan: OperationPlan | None = None, pre_report=None, mission: bool | None = None,
                 offline_roe_decision: OfflineDecision | None = None) -> None:
        self.config_path = config if isinstance(config, str) else None
        if pre_report is not None and operation_plan is None:
            raise ValueError("pre_report requires a bound operation")
        self.config = deepcopy(load_config(config))
        has_mission = "mission" in self.config
        if mission is not None and mission is not has_mission:
            raise ValueError("mission flag must match the config's mission section")
        self._mission = parse_mission(self.config["mission"]) if has_mission else None
        self.max_workers = self._mission.max_workers if self._mission else None
        self._operation_plan = operation_plan
        self._bound_response_failed = False
        if operation_plan is not None:
            self.config = bound_config(self.config, operation_plan, offline_roe_decision)
        elif offline_roe_decision is not None:
            raise ValueError("offline decision requires a bound operation")
        self.state = build_initial_state(self.config)
        if operation_plan is not None:
            self.state.operation_plan = operation_plan

        runtime_config = self.config["runtime"]
        effective_runtime = resolve_runtime_configuration(self.config)
        self.max_steps: int = runtime_config["max_steps"]
        self.timeout_seconds = effective_runtime.request_timeout_seconds
        max_run_seconds = effective_runtime.max_run_seconds
        if (
            isinstance(max_run_seconds, bool)
            or not isinstance(max_run_seconds, (int, float))
            or not math.isfinite(max_run_seconds)
            or max_run_seconds < 0
        ):
            raise ValueError("runtime.max_run_seconds must be a finite nonnegative number")
        self.max_run_seconds = run_seconds_or_unbounded(max_run_seconds)
        self._clock = time.monotonic
        self._run_deadline: float | None = None
        base_artifact_dir = Path(runtime_config.get("artifact_dir") or DEFAULT_ARTIFACT_DIR)
        self.analysis_body_preview_limit: int = int(
            runtime_config.get("analysis_body_preview_limit", ANALYSIS_BODY_PREVIEW_LIMIT)
        )
        self.verify_tls: bool = bool(runtime_config.get("tls_verify", True))
        self._pre_report = deepcopy(pre_report)
        self.action_step_count = 0
        self.execution_profile = resolve_execution_profile(self.config)
        # HITL Approval Workflow(프로젝트 지정 용어) 설정. 기본값은 항상
        # "자동 승인 없음 / 자동 실행 없음"이다.
        hitl_config = self.config.get("hitl", {})
        self.approval_mode: str = hitl_config.get("approval_mode", "record_only")
        self.allow_console_decision: bool = bool(
            hitl_config.get("allow_console_decision", False)
        )
        self.execute_after_approval_config: bool = bool(
            hitl_config.get("execute_after_approval", False)
        )
        self.allow_web_post: bool = hitl_config.get("allow_web_post") is True
        self.allowed_web_post_paths: list[str] = hitl_config.get("allowed_web_post_paths", [])
        self.approval_ttl_seconds = hitl_config.get("approval_ttl_seconds", 900)
        if (
            isinstance(self.approval_ttl_seconds, bool)
            or not isinstance(self.approval_ttl_seconds, int)
            or self.approval_ttl_seconds <= 0
        ):
            raise ValueError("hitl.approval_ttl_seconds must be a positive integer")
        self._pending_approval_actions: dict[str, ActionProposal] = {}
        self._pending_web_posts = self._pending_approval_actions
        self._consumed_approval_ids: set[str] = set()

        # Gateway Evidence Correlation(프로젝트 지정 용어) 설정. 기본값은
        # 항상 비활성화(disabled)다 — config에 `gateway.correlation.enabled:
        # true`가 명시된 경우에만 correlation을 시도한다.
        gateway_config = self.config.get("gateway", {})
        correlation_config = gateway_config.get("correlation", {})
        self.gateway_correlation_enabled: bool = bool(
            correlation_config.get("enabled", False)
        )
        self.gateway_events_file: str | None = correlation_config.get("events_file")
        self.correlation_adapters = CorrelationAdapterRegistry(
            [GatewayHttpCorrelationAdapter()]
        )
        self.last_gateway_correlation_summary: GatewayCorrelationSummary | None = None

        self.scope_guard = ScopeGuard()
        self.restraint_engine = RestraintEngine(enforce_roe=self.state.scope.enforce_roe)
        request_budget_config = runtime_config.get("request_budget", {})
        if not isinstance(request_budget_config, dict):
            raise ValueError(  # noqa: TRY004 - config schema errors remain ValueError.
                "runtime.request_budget must be a mapping"
            )
        self.request_budget = RequestBudget(
            max_requests=request_budget_config.get("max_requests", 100),
            max_requests_per_host=request_budget_config.get(
                "max_requests_per_host", 50
            ),
            min_interval_seconds=request_budget_config.get(
                "min_interval_seconds", 0.0
            ),
            max_retries=request_budget_config.get("max_retries", 0),
            retry_backoff_seconds=request_budget_config.get(
                "retry_backoff_seconds", 0.25
            ),
            max_retry_delay_seconds=request_budget_config.get(
                "max_retry_delay_seconds", 8.0
            ),
        )
        self.state.request_budget = self.request_budget.snapshot()
        self.response_filter = build_response_filter(
            self.config.get("roe_rs"),
            base_dir=(
                Path(self.config_path).resolve().parent
                if self.config_path is not None else Path.cwd()
            ),
        )
        if offline_roe_decision is not None:
            # Keep the validated ROE and capture limits. The default client is never
            # called or passed to an executor in a bound run.
            self.response_filter.model_client = OfflineDecisionClient(offline_roe_decision)
        self.http_executor = HttpExecutor(
            timeout_seconds=self.timeout_seconds,
            analysis_body_preview_limit=self.analysis_body_preview_limit,
            verify_tls=self.verify_tls,
            proxy_url=runtime_config.get("http_proxy_url"),
            response_body_limit=runtime_config.get(
                "response_body_limit", DEFAULT_RESPONSE_BODY_LIMIT
            ),
            response_diff_ignored_json_keys=tuple(
                runtime_config.get("response_diff_ignored_json_keys", [])
            ),
            request_budget=self.request_budget,
            retry_action_id_factory=self._allocate_action_id,
            require_post_approval=self.state.scope.enforce_roe,
            response_filter=self.response_filter,
        )
        configured_sessions = runtime_config.get("http_sessions", {})
        if not isinstance(configured_sessions, dict):
            raise ValueError(  # noqa: TRY004 - config schema errors remain ValueError.
                "runtime.http_sessions must be a mapping"
            )
        for session_ref, session_config in configured_sessions.items():
            if not isinstance(session_config, dict):
                raise ValueError(  # noqa: TRY004 - config schema errors remain ValueError.
                    "each runtime.http_sessions entry must be a mapping"
                )
            self.http_executor.session_manager.register(
                session_ref,
                origin=session_config.get("origin"),
                headers=session_config.get("headers"),
                cookies=session_config.get("cookies"),
            )
        self.state.available_session_refs = sorted(configured_sessions)
        # container 모드에서만 Docker 기반 shell executor를 연결한다.
        # 기본 web 모드에서는 shell_command를 실행하지 않는다.
        self.execution_mode: str = runtime_config.get(
            "execution_mode", WEB_EXECUTION_MODE
        )
        self.shell_executor: Any | None = None
        self.kali_executor: KaliToolExecutor | None = None
        if self.execution_mode == CONTAINER_EXECUTION_MODE:
            self.shell_executor = ContainerShellExecutor()
            self.kali_executor = KaliToolExecutor()
        self.__execution_grant_issuer = ExecutionGrantIssuer()
        self.action_router = ExecutorRouter(
            http_executor=self.http_executor,
            shell_executor=self.shell_executor,
            execution_mode=self.execution_mode,
            execution_grant_issuer=self.__execution_grant_issuer,
            kali_executor=self.kali_executor,
        )
        self.run_dir = OperationLifecycle.allocate_run_directory(base_artifact_dir, generate_run_id())
        self.run_id = self.run_dir.name
        self.evidence_store = EvidenceStore(
            artifact_dir=str(self.run_dir),
            secret_provider=self.http_executor.session_manager.secret_values,
            run_id=self.run_id,
        )
        self.action_audit_store = ActionAuditStore(
            artifact_dir=str(self.run_dir),
            secret_provider=self.http_executor.session_manager.secret_values,
            run_id=self.run_id,
        )
        self.graph_store = GraphStore(
            artifact_dir=str(self.run_dir),
            secret_provider=self.http_executor.session_manager.secret_values,
            run_id=self.run_id,
        )
        self.graph_recorder = RuntimeGraphRecorder(self.graph_store)
        self.graph_recorder.record_goal(self.state.goal_description)
        self.validator = SimpleValidator()
        self.hitl = ConsoleApproval(
            secret_provider=self.http_executor.session_manager.secret_values,
        )
        self.approval_workflow = ApprovalWorkflow()
        self.approval_store = ApprovalStore(
            artifact_dir=str(self.run_dir),
            secret_provider=self.http_executor.session_manager.secret_values,
        )
        self._next_action_id = 1
        self._assessment_trace_ids: dict[str, ActionProposal] = {}
        self.lifecycle = OperationLifecycle(self.run_dir, operation_plan)
        self.assessment_ledger = self.lifecycle.ledger

    def _assign_action_id(self, action: ActionProposal) -> None:
        """ActionProposal에 action_id를 부여한다. 이미 있으면 덮어쓰지 않는다."""
        if action.action_id is None:
            action.action_id = self._allocate_action_id()
            if self._operation_plan is not None:
                self._assessment_trace_ids[action.action_id] = action
        elif self._operation_plan is not None and self._assessment_trace_ids.get(action.action_id) is not action:
            # The transport echoes this value in a header. Do not accept caller-supplied bytes.
            raise PermissionError("bound requests require a runtime trace ID")

    def _audit_action(
        self,
        action: ActionProposal,
        *,
        stage: str,
        outcome: str,
        decision: DecisionRecord | None = None,
        reason: str | None = None,
        approval_request_id: str | None = None,
        approval_status: str | None = None,
        principal_ref: str | None = None,
        evidence_event_ids: tuple[str, ...] = (),
        planner_referenced_fact_ids: tuple[str, ...] = (),
    ) -> None:
        proposal = (
            self.graph_store.find_node(NodeType.ACTION_PROPOSAL, action.action_id)
            if action.action_id is not None
            else None
        )
        if proposal is None and (decision is not None or stage == "proposal_review"):
            self.graph_recorder.record_proposal(
                action,
                action_key=self.state.action_key(action),
                planner_referenced_fact_ids=planner_referenced_fact_ids,
            )
        if decision is not None:
            self.graph_recorder.record_decision(action, decision)
        self.action_audit_store.record(
            action,
            stage=stage,
            outcome=outcome,
            decision_id=decision.decision_id if decision is not None else None,
            reason=reason,
            approval_request_id=approval_request_id,
            approval_status=approval_status,
            principal_ref=principal_ref,
            evidence_event_ids=evidence_event_ids,
        )

    def _operation_closed(self) -> bool:
        # Another finalizer may have committed the ledger while this object lived.
        return self.lifecycle.stopped or self.assessment_ledger.terminal_reason() is not None

    def __dispatch_authorized_action(
        self,
        action: ActionProposal,
        *,
        authorization: HttpExecutionAuthorization | None = None,
        approval_request_id: str | None = None,
    ) -> Any:
        """Issue an opaque exact-action grant at the final runtime boundary."""
        if self._operation_closed() or self._bound_response_failed:
            raise PermissionError("closed operation denies dispatch")
        if self._stop_if_run_deadline_exceeded():
            raise BoundDeadlineExceeded("operation deadline exceeded")
        if self._operation_plan is not None:
            if (not pinned_read(self._operation_plan, action)
                    or not anonymous_session(self.http_executor.session_manager.get(None))):
                raise PermissionError("operation plan denies dispatch")
            if self._stop_if_run_deadline_exceeded():
                raise BoundDeadlineExceeded("operation deadline exceeded")
        if getattr(self.action_router, "requires_execution_grant", False):
            grant = self.__execution_grant_issuer.issue(
                action,
                approval_request_id=approval_request_id,
            )
            return self.action_router.execute(
                action,
                authorization=authorization,
                execution_grant=grant,
            )
        if authorization is not None:
            return self.action_router.execute(action, authorization=authorization)
        return self.action_router.execute(action)

    def _allocate_action_id(self) -> str:
        action_id = f"action_{self._next_action_id:04d}"
        self._next_action_id += 1
        self.state.action_ids.append(action_id)
        return action_id

    def _project_graph_state(self) -> None:
        """Refresh planner-facing lifecycle history from the persisted run graph."""
        project_graph_to_agent_state(self.graph_store, self.state)

    def _validated_planner_fact_ids(
        self,
        fact_ids: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Accept only Fact refs that exist in this run's GraphStore."""
        for fact_id in fact_ids:
            if self.graph_store.find_node(NodeType.FACT, fact_id) is None:
                raise ValueError(f"planner가 참조한 Fact를 찾을 수 없습니다: {fact_id}")
        return fact_ids

    def _stop_if_run_deadline_exceeded(self) -> bool:
        wall_deadline = self._operation_plan.deadline_at if self._operation_plan is not None else None
        if ((wall_deadline is None or datetime.now(UTC) < wall_deadline)
                and (self._run_deadline is None or self._clock() < self._run_deadline)):
            return False
        self.request_budget.stop("run_deadline_exceeded")
        return True

    def _console_text(self, value: Any) -> str:
        """Redact runtime-owned secrets before writing dynamic text to stdout."""
        return self._stdout_safe(
            redact_text(str(value), self.evidence_store.secret_provider())
        )

    def _console_url(self, value: str) -> str:
        """Redact query values and runtime-owned secrets in console URLs."""
        return self._stdout_safe(redact_url(value, self.evidence_store.secret_provider()))

    @staticmethod
    def _stdout_safe(value: str) -> str:
        """Return text that the active Windows console encoding can print safely."""
        encoding = getattr(sys.stdout, "encoding", None)
        if not encoding:
            return value
        return value.encode(encoding, errors="replace").decode(encoding)

    def _write_run_json(self, name: str, payload: dict) -> None:
        path = self.run_dir / name
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(redact(payload, known_secrets=self.evidence_store.secret_provider()),
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    def _save_work_results(self, work: dict, reason: str) -> None:
        self._write_run_json("work-results.json", work)
        if self.max_workers is None:
            return
        self._write_run_json("mission.json", mission_record(
            self._mission, run_id=self.run_id, work=work, reason=reason,
            action_steps=self.action_step_count,
        ))

    def run(self, *, artifact_store=None) -> AgentState:
        return self.lifecycle.run_runtime(self, artifact_store=artifact_store)

    def process_worker_proposal(
        self,
        action: ActionProposal,
        *,
        planner_referenced_fact_ids: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        """Review one explicit proposal. Offline work never calls this API."""
        if self._operation_closed() or self._bound_response_failed:
            return {"decision": "operation_stopped"}
        if (self._operation_plan is not None and self._operation_plan.artifact_refs
                and set(self._operation_plan.artifact_refs) - self.lifecycle.verified_artifact_refs()):
            raise ValueError("approved artifacts require verification before a manual proposal")
        if self._run_deadline is None:
            self._run_deadline = self._clock() + self.max_run_seconds
        if self._stop_if_run_deadline_exceeded():
            return {"decision": "run_deadline_exceeded"}
        if self.action_step_count >= self.max_steps:
            return {"decision": "max_steps_reached"}

        try:
            referenced = self._validated_planner_fact_ids(planner_referenced_fact_ids)
        except ValueError as exc:
            return {"decision": "invalid_fact_reference", "reason": str(exc)}
        self.action_step_count += 1
        self.state._known_secrets = self.evidence_store.secret_provider()
        self._project_graph_state()
        decision = self._preflight_action(
            action, planner_referenced_fact_ids=referenced
        )
        if self._stop_if_run_deadline_exceeded():
            return {"decision": "run_deadline_exceeded"}
        if decision.outcome == DecisionOutcome.DENY:
            result = {"decision": "denied", "reason": decision.reason}
        elif decision.outcome == DecisionOutcome.REQUIRE_APPROVAL:
            request = self._request_action_approval(action)
            result = {"decision": "approval_required", "request_id": request.request_id}
        else:
            execution = self._execute_and_record(action, return_execution_result=True)
            execution_result, save_result = execution[:2]
            result = {
                "decision": "executed",
                "response": getattr(execution_result, "response", {}),
                "error": getattr(execution_result, "error", None),
                "evidence_event_id": getattr(save_result, "event_id", None),
            }
        return redact(result, known_secrets=self.evidence_store.secret_provider())

    def _scope_decision(self, action: ActionProposal) -> DecisionRecord:
        decision = self.scope_guard.evaluate(self.state.scope, action)
        if decision.allowed and self._operation_plan is not None and (
            not pinned_read(self._operation_plan, action) or not anonymous_session(self.http_executor.session_manager.get(None))
        ):
            return replace(decision, outcome=DecisionOutcome.DENY, reason="operation plan denies action",
                           actor="operation_plan", policy_ref="pinned_read", matched_rule=None)
        return decision

    def _preflight_action(
        self,
        action: ActionProposal,
        *,
        planner_referenced_fact_ids: tuple[str, ...] = (),
    ) -> DecisionRecord:
        """Run the shared schema and policy review before any execution path."""
        action.validate()
        self._assign_action_id(action)
        self._audit_action(
            action,
            stage="proposal_review",
            outcome="valid",
            planner_referenced_fact_ids=planner_referenced_fact_ids,
        )
        scope_result = self._scope_decision(action)
        self.state.add_decision_record(scope_result)
        self._audit_action(
            action,
            stage="scope_recheck",
            outcome="allowed" if scope_result.allowed else "denied",
            decision=scope_result,
            reason=scope_result.reason,
        )
        if not scope_result.allowed:
            decision_result = scope_result
        else:
            decision_result = self.restraint_engine.decide(self.state, action)
            self.state.add_decision_record(decision_result)
            self._audit_action(
                action,
                stage="restraint_recheck",
                outcome=decision_result.legacy_label,
                decision=decision_result,
                reason=decision_result.reason,
            )
        if decision_result.outcome == DecisionOutcome.DENY:
            self.state.mark_skipped(action, decision_result.reason)
        return decision_result

    def _execute_and_record(
        self,
        action: ActionProposal,
        *,
        approval_request_id: str | None = None,
        evidence_context: EvidenceContext | None = None,
        response_secret_extraction: JsonResponseSecretExtraction | None = None,
        return_execution_result: bool = False,
    ) -> Any:
        """Recheck scope, restraint and exact approval before dispatch and accounting."""
        action.validate()
        submitted_action = action
        self._assign_action_id(submitted_action)
        action = ActionProposal.from_envelope(submitted_action.to_envelope())
        scope_result = self._scope_decision(action)
        self.state.add_decision_record(scope_result)
        self._audit_action(
            action,
            stage="scope_recheck",
            outcome="allowed" if scope_result.allowed else "denied",
            decision=scope_result,
            reason=scope_result.reason,
        )
        if not scope_result.allowed:
            self.state.mark_skipped(action, scope_result.reason)
            raise PermissionError(f"scope denied: {scope_result.reason}")

        restraint_result = self.restraint_engine.decide(self.state, action)
        self.state.add_decision_record(restraint_result)
        self._audit_action(
            action,
            stage="restraint_recheck",
            outcome=restraint_result.legacy_label,
            decision=restraint_result,
            reason=restraint_result.reason,
        )
        if restraint_result.outcome == DecisionOutcome.DENY:
            self.state.mark_skipped(action, restraint_result.reason)
            raise PermissionError(f"restraint denied: {restraint_result.reason}")
        if (
            restraint_result.outcome == DecisionOutcome.REQUIRE_APPROVAL
            and approval_request_id is None
        ):
            raise PermissionError(
                f"human approval required: {restraint_result.reason}"
            )

        authorization = None
        claimed_approval_request_id = None
        if approval_request_id is not None:
            request = self.approval_workflow.requests.get(approval_request_id)
            current_principal_ref = (
                evidence_context.principal_ref
                if evidence_context is not None
                else None
            )
            if (request is None or request.request_id in self._consumed_approval_ids
                    or self._pending_approval_actions.get(request.request_id)
                    is not submitted_action
                    or not self._is_authorized_action(
                        request,
                        action,
                        principal_ref=current_principal_ref,
                    )):
                raise PermissionError("action requires a matching, unused, exact approval")
            decision = self.approval_workflow.decisions.get(request.request_id)
            approval_binding = self._approval_binding_for_action(
                action,
                principal_ref=current_principal_ref,
                expires_at=(decision.expires_at if decision is not None else None),
            )
            if not self.approval_workflow.claim_for_execution(
                request.request_id,
                approval_binding=approval_binding,
            ):
                raise PermissionError("action requires a matching, unused, exact approval")
            claimed_approval_request_id = request.request_id
            if action.action_type == "http_request":
                authorization = HttpExecutionAuthorization(
                    approval_request_id=request.request_id,
                    request_fingerprint=action.http_fingerprint(),
                    response_secret_extraction=response_secret_extraction,
                )
        elif (
            self.state.scope.enforce_roe
            and action.action_type == "http_request"
            and action.method == "POST"
        ):
            raise PermissionError("POST requires a matching, unused, exact approval")
        elif response_secret_extraction is not None:
            raise PermissionError(
                "response secret extraction requires a matching approved auth action"
            )

        if action.action_type in ("shell_command", "kali_tool"):
            shell_evidence_context = evidence_context or EvidenceContext(
                session_ref=action.session_ref,
                principal_ref=(
                    current_principal_ref
                    if claimed_approval_request_id is not None
                    else None
                ),
                proposal_decision=(
                    "ASK_HUMAN"
                    if claimed_approval_request_id is not None
                    else "EXECUTE"
                ),
                approval_request_id=claimed_approval_request_id,
            )
            record_fn = (
                self.__execute_and_record_kali_tool
                if action.action_type == "kali_tool"
                else self.__execute_and_record_shell_command
            )
            try:
                execution_result, save_result = record_fn(
                    action,
                    approval_granted=claimed_approval_request_id is not None,
                    evidence_context=shell_evidence_context,
                    return_execution_result=True,
                )
            except BaseException:
                if claimed_approval_request_id is not None:
                    self.approval_workflow.finalize_execution(
                        claimed_approval_request_id,
                        wire_attempted=True,
                    )
                raise
            if claimed_approval_request_id is not None:
                self.approval_workflow.finalize_execution(
                    claimed_approval_request_id,
                    wire_attempted=effect_attempted(execution_result),
                )
                request = self.approval_workflow.requests[claimed_approval_request_id]
                self.approval_store.save_request(request)
                if effect_attempted(execution_result):
                    self._consumed_approval_ids.add(claimed_approval_request_id)
            if return_execution_result:
                return execution_result, save_result
            return save_result

        try:
            execution_result = self.__dispatch_authorized_action(
                action,
                authorization=authorization,
                approval_request_id=claimed_approval_request_id,
            )
        except BaseException:
            if claimed_approval_request_id is not None:
                self.approval_workflow.finalize_execution(
                    claimed_approval_request_id,
                    wire_attempted=True,
                )
                request = self.approval_workflow.requests[claimed_approval_request_id]
                self.approval_store.save_request(request)
                self._consumed_approval_ids.add(claimed_approval_request_id)
            raise
        if self._operation_plan is not None and execution_result.error:
            # Transport and extraction errors remain failures. ROE-RS bypasses
            # are successful results and therefore do not enter this branch.
            self._bound_response_failed = True
            execution_result = replace(
                execution_result, response={"status_code": execution_result.response.get("status_code"),
                                            "headers": {}, "body_preview": "", "content_type": None},
                response_summary=None, analysis_body_preview="", stop_reason="request_failed",
                error="request failed",
            )
        if claimed_approval_request_id is not None:
            if not self.approval_workflow.finalize_execution(
                claimed_approval_request_id,
                wire_attempted=effect_attempted(execution_result),
            ):
                raise PermissionError("approval execution claim could not be finalized")
            request = self.approval_workflow.requests[claimed_approval_request_id]
            self.approval_store.save_request(request)
            if effect_attempted(execution_result):
                self._consumed_approval_ids.add(claimed_approval_request_id)
        self.state.request_budget = self.request_budget.snapshot()

        if evidence_context is None:
            evidence_context = EvidenceContext(
                session_ref=action.session_ref,
                proposal_decision="ASK_HUMAN" if approval_request_id else "EXECUTE",
                approval_request_id=approval_request_id,
            )

        previous_save_result = None
        previous_context = evidence_context
        for previous_attempt in execution_result.previous_attempts:
            previous_action = replace(
                action,
                action_id=previous_attempt.action_id,
            )
            if previous_save_result is not None:
                previous_context = replace(
                    evidence_context,
                    parent_event_id=previous_save_result.event_id,
                )
            previous_save_result = self._save_http_evidence_event(
                previous_action,
                previous_attempt.result,
                previous_context,
                proposal_action_id=action.action_id,
            )

        if execution_result.blocked_before_wire:
            self._audit_action(
                action,
                stage="dispatch_blocked",
                outcome="blocked_before_wire",
                reason=execution_result.stop_reason or execution_result.error,
                approval_request_id=claimed_approval_request_id,
            )
            if execution_result.previous_attempts:
                self.state.mark_attempted(action)
                self.state.update_from_http_result(
                    action,
                    execution_result.previous_attempts[-1].result,
                )
            else:
                self.state.mark_skipped(
                    action,
                    execution_result.stop_reason
                    or execution_result.error
                    or "request_blocked",
                )
            if return_execution_result:
                return execution_result, previous_save_result, []
            return previous_save_result

        if not effect_attempted(execution_result):
            self._audit_action(
                action,
                stage="dispatch_blocked",
                outcome="no_effect",
                reason=execution_result.stop_reason or execution_result.error,
                approval_request_id=claimed_approval_request_id,
            )
            self.state.mark_skipped(
                action,
                execution_result.stop_reason or execution_result.error or "request_blocked",
            )
            if return_execution_result:
                return execution_result, None, []
            return None
        final_action = replace(
            action,
            action_id=execution_result.request.get("action_id") or action.action_id,
        )
        self.state.mark_attempted(final_action)
        self.state.update_from_http_result(final_action, execution_result)

        if previous_save_result is not None:
            evidence_context = replace(
                evidence_context,
                parent_event_id=previous_save_result.event_id,
            )
        save_result = self._save_http_evidence_event(
            final_action,
            execution_result,
            evidence_context,
            proposal_action_id=action.action_id,
        )
        self._audit_action(
            final_action,
            stage="effect_recorded",
            outcome="completed" if execution_result.error is None else "error",
            reason=execution_result.error,
            approval_request_id=claimed_approval_request_id,
            evidence_event_ids=(save_result.event_id,),
        )

        self._maybe_record_evidence_finding(
            final_action, execution_result, save_result.event_id
        )

        finding = self.validator.validate(final_action, execution_result)
        for finding_text in self._as_finding_list(finding):
            self.state.add_finding(finding_text)
            print(f"Finding: {self._console_text(finding_text)}")

        if return_execution_result:
            return execution_result, save_result, []
        return save_result

    def _save_http_evidence_event(
        self,
        action: ActionProposal,
        execution_result: Any,
        evidence_context: EvidenceContext,
        *,
        proposal_action_id: str,
    ) -> Any:
        save_result = self.evidence_store.save_effect(
            action,
            execution_result,
            context=evidence_context,
        )
        if save_result is None:
            raise ValueError("HTTP effect evidence requires an attempted wire action")
        self.state.add_evidence_ref(
            save_result.event_id,
            save_result.summary,
            action_id=action.action_id,
            workflow_id=evidence_context.workflow_id,
            step_id=evidence_context.step_id,
            parent_event_id=evidence_context.parent_event_id,
            session_ref=evidence_context.session_ref,
            principal_ref=evidence_context.principal_ref,
            proposal_decision=evidence_context.proposal_decision,
            approval_request_id=evidence_context.approval_request_id,
        )
        self.graph_recorder.record_execution_and_evidence(
            action,
            execution_result,
            proposal_action_id=proposal_action_id,
            event_id=save_result.event_id,
            summary=save_result.summary,
            approval_request_id=evidence_context.approval_request_id,
            evidence_payload=evidence_context.to_dict(),
        )
        self._project_graph_state()
        self.state.set_surface_evidence_event_id(
            web_url_without_query_values(action.url),
            save_result.event_id,
            action=action,
        )
        print(
            f"Evidence: {save_result.event_id} -> "
            f"{self._console_text(save_result.summary)}"
        )
        return save_result

    def __execute_and_record_shell_command(
        self,
        action: ActionProposal,
        *,
        approval_granted: bool = False,
        evidence_context: EvidenceContext | None = None,
        return_execution_result: bool = False,
    ) -> Any:
        """container shell command 전용 실행·기록 경로.

        ExecutorRouter.execute(action) -> stdout/stderr/exit_code ->
        EvidenceStore.save_effect() -> state.update_from_shell_execution_result()
        -> shell execution observer 순서로만
        처리한다. http_request 전용 처리(URL 기반 surface expansion/
        evidence finding/HITL approval candidate)는 전혀 호출하지 않는다
        -- shell_command에는 URL/HTML 응답이 없다.

        Observer는 "명령이 container 안에서 실행 완료되었다"는 사실만
        정보성 finding으로 남긴다.
        """
        action.validate()
        scope_result = self._scope_decision(action)
        self.state.add_decision_record(scope_result)
        self._audit_action(
            action,
            stage="scope_recheck",
            outcome="allowed" if scope_result.allowed else "denied",
            decision=scope_result,
            reason=scope_result.reason,
        )
        if not scope_result.allowed:
            self.state.mark_skipped(action, scope_result.reason)
            raise PermissionError(f"scope denied: {scope_result.reason}")
        restraint_result = self.restraint_engine.decide(self.state, action)
        self.state.add_decision_record(restraint_result)
        self._audit_action(
            action,
            stage="restraint_recheck",
            outcome=restraint_result.legacy_label,
            decision=restraint_result,
            reason=restraint_result.reason,
        )
        if restraint_result.outcome != DecisionOutcome.ALLOW and not (
            approval_granted
            and restraint_result.outcome == DecisionOutcome.REQUIRE_APPROVAL
        ):
            if restraint_result.outcome == DecisionOutcome.DENY:
                self.state.mark_skipped(action, restraint_result.reason)
            raise PermissionError(
                f"shell execution preflight denied: {restraint_result.reason}"
            )

        execution_result = self.__dispatch_authorized_action(action)
        if not effect_attempted(execution_result):
            self._audit_action(
                action,
                stage="dispatch_blocked",
                outcome="no_effect",
                reason=execution_result.error,
                approval_request_id=(
                    evidence_context.approval_request_id if evidence_context else None
                ),
            )
            if return_execution_result:
                return execution_result, None
            return None
        if self.response_filter is not None:
            if not isinstance(execution_result, ContainerShellExecutionResult):
                raise TypeError("ROE-RS requires a typed shell execution result")
            execution_result = self.response_filter.filter_shell_result(execution_result)
        self.state.mark_attempted(action)
        self.state.update_from_shell_execution_result(action, execution_result)

        save_result = self.evidence_store.save_effect(
            action,
            execution_result,
            context=evidence_context,
        )
        if save_result is None:
            raise ValueError("shell effect evidence requires an attempted effect")
        self.state.add_evidence_ref(
            save_result.event_id,
            save_result.summary,
            action_id=action.action_id,
            workflow_id=evidence_context.workflow_id if evidence_context else None,
            step_id=evidence_context.step_id if evidence_context else None,
            parent_event_id=evidence_context.parent_event_id if evidence_context else None,
            session_ref=evidence_context.session_ref if evidence_context else None,
            principal_ref=evidence_context.principal_ref if evidence_context else None,
            proposal_decision=(
                evidence_context.proposal_decision if evidence_context else None
            ),
            approval_request_id=(
                evidence_context.approval_request_id if evidence_context else None
            ),
        )
        self.graph_recorder.record_execution_and_evidence(
            action,
            execution_result,
            proposal_action_id=action.action_id or "",
            event_id=save_result.event_id,
            summary=save_result.summary,
            approval_request_id=(
                evidence_context.approval_request_id if evidence_context else None
            ),
            evidence_payload=(evidence_context.to_dict() if evidence_context else None),
        )
        self._project_graph_state()
        print(f"Evidence: {save_result.event_id} -> {self._console_text(save_result.summary)}")
        self._audit_action(
            action,
            stage="effect_recorded",
            outcome="completed" if execution_result.error is None else "error",
            reason=execution_result.error,
            approval_request_id=(
                evidence_context.approval_request_id if evidence_context else None
            ),
            evidence_event_ids=(save_result.event_id,),
        )

        shell_finding = observe_shell_execution(action, execution_result)
        if shell_finding is not None:
            self.state.add_finding(shell_finding.summary)
            self.graph_recorder.record_fact(
                shell_finding,
                source_kind="shell_execution_finding",
                evidence_event_id=save_result.event_id,
            )
            print(
                f"Shell Finding: {self._console_text(shell_finding.title)} -> "
                f"{self._console_text(shell_finding.summary)}"
            )

        if return_execution_result:
            return execution_result, save_result
        return save_result

    def __execute_and_record_kali_tool(
        self,
        action: ActionProposal,
        *,
        approval_granted: bool = False,
        evidence_context: EvidenceContext | None = None,
        return_execution_result: bool = False,
    ) -> Any:
        """kali_tool 전용 실행·기록 경로.

        shell_command 경로와 같은 scope/restraint preflight를 거치고,
        ExecutorRouter.execute(action) → stdout/stderr/exit_code →
        EvidenceStore.save_effect() → state.update_from_kali_tool_result()
        순서로 처리한다.
        """
        action.validate()
        scope_result = self._scope_decision(action)
        self.state.add_decision_record(scope_result)
        self._audit_action(
            action,
            stage="scope_recheck",
            outcome="allowed" if scope_result.allowed else "denied",
            decision=scope_result,
            reason=scope_result.reason,
        )
        if not scope_result.allowed:
            self.state.mark_skipped(action, scope_result.reason)
            raise PermissionError(f"scope denied: {scope_result.reason}")
        restraint_result = self.restraint_engine.decide(self.state, action)
        self.state.add_decision_record(restraint_result)
        self._audit_action(
            action,
            stage="restraint_recheck",
            outcome=restraint_result.legacy_label,
            decision=restraint_result,
            reason=restraint_result.reason,
        )
        if restraint_result.outcome != DecisionOutcome.ALLOW and not (
            approval_granted
            and restraint_result.outcome == DecisionOutcome.REQUIRE_APPROVAL
        ):
            if restraint_result.outcome == DecisionOutcome.DENY:
                self.state.mark_skipped(action, restraint_result.reason)
            raise PermissionError(
                f"kali_tool preflight denied: {restraint_result.reason}"
            )

        execution_result = self.__dispatch_authorized_action(action)
        if not effect_attempted(execution_result):
            self._audit_action(
                action,
                stage="dispatch_blocked",
                outcome="no_effect",
                reason=execution_result.error if hasattr(execution_result, "error") else str(execution_result),
                approval_request_id=(
                    evidence_context.approval_request_id if evidence_context else None
                ),
            )
            if return_execution_result:
                return execution_result, None
            return None

        self.state.mark_attempted(action)
        self.state.update_from_kali_tool_result(action, execution_result)

        save_result = self.evidence_store.save_effect(
            action,
            execution_result,
            context=evidence_context,
        )
        if save_result is None:
            raise ValueError("kali_tool effect evidence requires an attempted effect")
        self.state.add_evidence_ref(
            save_result.event_id,
            save_result.summary,
            action_id=action.action_id,
            workflow_id=evidence_context.workflow_id if evidence_context else None,
            step_id=evidence_context.step_id if evidence_context else None,
            parent_event_id=evidence_context.parent_event_id if evidence_context else None,
            session_ref=evidence_context.session_ref if evidence_context else None,
            principal_ref=evidence_context.principal_ref if evidence_context else None,
            proposal_decision=(
                evidence_context.proposal_decision if evidence_context else None
            ),
            approval_request_id=(
                evidence_context.approval_request_id if evidence_context else None
            ),
        )
        self.graph_recorder.record_execution_and_evidence(
            action,
            execution_result,
            proposal_action_id=action.action_id or "",
            event_id=save_result.event_id,
            summary=save_result.summary,
            approval_request_id=(
                evidence_context.approval_request_id if evidence_context else None
            ),
            evidence_payload=(evidence_context.to_dict() if evidence_context else None),
        )
        self._project_graph_state()
        print(f"Evidence: {save_result.event_id} -> {self._console_text(save_result.summary)}")
        self._audit_action(
            action,
            stage="effect_recorded",
            outcome="completed" if (
                (hasattr(execution_result, "error") and execution_result.error is None)
                or (isinstance(execution_result, dict) and not execution_result.get("error"))
            ) else "error",
            reason=execution_result.error if hasattr(execution_result, "error") else execution_result.get("error"),
            approval_request_id=(
                evidence_context.approval_request_id if evidence_context else None
            ),
            evidence_event_ids=(save_result.event_id,),
        )

        kali_finding = observe_shell_execution(action, execution_result)
        if kali_finding is not None:
            self.state.add_finding(kali_finding.summary)
            self.graph_recorder.record_fact(
                kali_finding,
                source_kind="kali_tool_finding",
                evidence_event_id=save_result.event_id,
            )
            print(
                f"Kali Finding: {self._console_text(kali_finding.title)} -> "
                f"{self._console_text(kali_finding.summary)}"
            )

        self._maybe_record_kali_evidence_findings(
            action, execution_result, save_result.event_id
        )

        if return_execution_result:
            return execution_result, save_result
        return save_result

    def _maybe_record_evidence_finding(
        self, action: ActionProposal, execution_result: Any, evidence_event_id: str
    ) -> None:
        """Evidence-based Finding Validator(프로젝트 지정 용어) 연결.

        방금 저장된 Evidence(status_code/content_type)와, 그 action.url이
        state.attack_surfaces에서 이미 분류된 surface_type(있다면)만
        읽어 EvidenceFinding을 만들 수 있으면 만들고 state.evidence_findings에
        기록한다. LLM 자기보고(action.reason 등)는 전혀 참조하지 않고,
        오직 실제로 저장된 HTTP 응답 사실만 근거로 삼는다. 새 요청을
        만들거나 실행하지 않는다.
        """
        response = getattr(execution_result, "response", None) or {}
        status_code = response.get("status_code")
        content_type = response.get("content_type")
        body_preview = response.get("body_preview")
        surface_type = self._surface_type_for_action(action)

        findings = build_findings_from_evidence(
            url=action.url,
            status_code=status_code,
            content_type=content_type,
            surface_type=surface_type,
            evidence_event_id=evidence_event_id,
            action_id=action.action_id,
            body_preview=body_preview,
        )
        for finding in findings:
            self.state.add_evidence_finding(finding)
            self.graph_recorder.record_fact(
                finding,
                source_kind="evidence_finding",
                evidence_event_id=evidence_event_id,
            )
            print(
                f"Evidence Finding: {self._console_text(finding.title)} -> "
                f"{self._console_url(finding.url)}"
            )

    def _maybe_record_kali_evidence_findings(
        self, action: ActionProposal, execution_result: Any, evidence_event_id: str
    ) -> None:
        """kali_tool stdout에서 스캐너 보고 취약점 후보를 evidence_findings로 등록한다.

        HTTP 경로의 `_maybe_record_evidence_finding`과 대칭을 이룬다. nuclei/sqlmap
        출력에서 구조화된 취약점 신호만 보수적으로 추출해 EvidenceFinding으로 만들고,
        HTTP finding과 동일하게 state.evidence_findings + graph에 기록한다. 이로써
        kali로 찾은 취약점도 report/phase gate/검증 라이프사이클을 그대로 탄다.

        stdout은 UNTRUSTED(공격자 제어 가능)이며, 추출기가 길이/개수를 제한한다.
        생성된 finding은 모두 "스캐너 보고 후보"로 검증이 필요하다.
        """
        tool = getattr(action, "tool_name", "") or getattr(action, "tool", "")
        args = getattr(action, "tool_args", "") or getattr(action, "args", "")
        if isinstance(execution_result, dict):
            if execution_result.get("error"):
                return
            response = execution_result.get("response") or {}
        else:
            if getattr(execution_result, "error", None):
                return
            response = getattr(execution_result, "response", None) or {}
        stdout = response.get("stdout") or ""
        if not isinstance(stdout, str) or not stdout:
            return

        findings = build_findings_from_kali_output(
            tool=tool,
            args=args,
            stdout=stdout,
            evidence_event_id=evidence_event_id,
            action_id=action.action_id,
        )
        for finding in findings:
            self.state.add_evidence_finding(finding)
            self.graph_recorder.record_fact(
                finding,
                source_kind="evidence_finding",
                evidence_event_id=evidence_event_id,
            )
            print(
                f"Kali Evidence Finding: {self._console_text(finding.title)} "
                f"[{finding.severity}]"
            )

    def _surface_type_for_action(self, action: ActionProposal) -> str | None:
        """state.attack_surfaces에서 action identity에 해당하는 surface_type을 찾는다.

        없으면 None을 반환한다. 이 메서드는 새 분류를 만들지 않고,
        이미 Surface Memory(프로젝트 지정 용어)가 기록한 값만 읽는다.
        """
        action_identity = action.logical_http_identity()[:3]
        for surface in self.state.attack_surfaces:
            if (
                endpoint_discovery_identity(surface.url, surface.endpoint)[:3]
                == action_identity
            ):
                return surface.surface_type
        return None

    def _web_post_policy_allows(self, action: ActionProposal) -> bool:
        parsed = urlparse(action.url)
        try:
            port = parsed.port or DEFAULT_SCHEME_PORTS.get(parsed.scheme, 0)
        except ValueError:
            return False
        if not self.state.scope.allows(parsed.hostname or "", parsed.scheme, port):
            return False
        # Exact, user-configured endpoint allowlist. A wildcard or missing list never grants POST.
        if not self.allow_web_post or not isinstance(self.allowed_web_post_paths, list):
            return False
        if parsed.path not in self.allowed_web_post_paths or action.risk == "high":
            return False
        if any(word in parsed.path.lower() for word in ("delete", "remove", "destroy", "purchase", "checkout")):
            return False
        return self.execution_mode == WEB_EXECUTION_MODE

    def _approval_binding_for_action(
        self,
        action: ActionProposal,
        *,
        principal_ref: str | None = None,
        expires_at: str | None = None,
    ) -> ApprovalBinding:
        scope_result = self._scope_decision(action)
        self.state.add_decision_record(scope_result)
        self._audit_action(
            action,
            stage="scope_recheck",
            outcome="allowed" if scope_result.allowed else "denied",
            decision=scope_result,
            reason=scope_result.reason,
        )
        if not scope_result.allowed:
            raise ValueError(f"cannot approve out-of-scope action: {scope_result.reason}")
        return ApprovalBinding(
            action_type=action.action_type,
            normalized_target=scope_result.normalized_target,
            principal_ref=principal_ref,
            session_ref=action.session_ref,
            typed_payload_digest=action.typed_payload_digest(),
            impact_ceiling=action.approval_impact_ceiling(),
            expires_at=(
                expires_at
                or (
                    datetime.now(UTC) + timedelta(seconds=self.approval_ttl_seconds)
                ).isoformat()
            ),
        )

    def _request_web_post_approval(
        self,
        action: ActionProposal,
        *,
        principal_ref: str | None = None,
    ) -> ApprovalRequest:
        """Request fingerprint/parameter keys are auditable; body values remain in memory."""
        action.validate()
        if action.action_type != "http_request" or action.method != "POST":
            raise ValueError("only HTTP POST uses this approval path")
        return self._request_action_approval(action, principal_ref=principal_ref)

    def _request_action_approval(
        self,
        action: ActionProposal,
        *,
        principal_ref: str | None = None,
    ) -> ApprovalRequest:
        """Create an executable approval for one exact typed action."""
        action.validate()
        self._assign_action_id(action)
        permitted = (
            self._web_post_policy_allows(action)
            if action.action_type == "http_request" and action.method == "POST"
            else True
        )
        approval_binding = self._approval_binding_for_action(
            action,
            principal_ref=principal_ref,
        )
        parsed = urlparse(action.url) if action.action_type == "http_request" else None
        query_parameter_names = (
            {
                name
                for name, _ in parse_qsl(parsed.query, keep_blank_values=True)
                if name
            }
            | set(action.query)
            if parsed is not None
            else set()
        )
        body_parameter_prefix = (
            action.body_kind if action.body_kind in {"form", "json"} else "body"
        )
        parameter_keys = {
            *(f"query:{name}" for name in query_parameter_names),
            *(
                f"{body_parameter_prefix}:{name}"
                for name in (
                    action.body if isinstance(action.body, dict) else {}
                )
            ),
        }
        request = self.approval_workflow.create_request(
            proposed_action_id=action.action_id, source="manual",
            target_url=(
                web_url_without_query_values(action.url)
                if action.action_type == "http_request"
                else f"container://{action.container_id}"
            ),
            method=action.method, action_type=action.action_type, surface_type=None,
            policy=(
                "explicit_web_post"
                if action.action_type == "http_request" and action.method == "POST"
                else "exact_typed_action"
            ),
            risk=action.risk, may_modify_state=action.may_modify_state,
            reason="Exact typed action requires explicit human approval.",
            in_scope=True,
            web_post_opt_in=permitted,
            parameter_keys=sorted(parameter_keys),
            approval_binding=approval_binding,
            approval_executable=permitted,
        )
        self._pending_web_posts[request.request_id] = action
        self.state.add_approval_request(request)
        self.approval_store.save_request(request)
        return request

    def _is_authorized_action(
        self,
        request: ApprovalRequest,
        action: ActionProposal,
        *,
        principal_ref: str | None = None,
    ) -> bool:
        decision = self.approval_workflow.decisions.get(request.request_id)
        if decision is None:
            return False
        try:
            approval_binding = self._approval_binding_for_action(
                action,
                principal_ref=principal_ref,
                expires_at=decision.expires_at,
            )
        except (TypeError, ValueError):
            return False
        approved = self.approval_workflow.is_approved_for_execution(
            request.request_id,
            approval_binding=approval_binding,
        )
        if request.status == "expired":
            self.approval_store.save_request(request)
        return bool(
            self.approval_workflow.requests.get(request.request_id) is request
            and self.execute_after_approval_config
            and approved
            and decision.request_fingerprint
            and decision.request_fingerprint == approval_binding.fingerprint()
        )

    def _is_authorized_web_post(
        self,
        request: ApprovalRequest,
        action: ActionProposal,
        *,
        principal_ref: str | None = None,
    ) -> bool:
        if not self._is_authorized_action(
            request,
            action,
            principal_ref=principal_ref,
        ):
            return False
        try:
            reviewed = review_action_proposal(
                self.state,
                action,
                restraint_engine=self.restraint_engine,
                scope_guard=self.scope_guard,
            )
            for decision in reviewed.decision_records:
                self.state.add_decision_record(decision)
                is_scope_decision = decision.stage.value == "scope"
                self._audit_action(
                    action,
                    stage=f"{decision.stage.value}_recheck",
                    outcome=(
                        ("allowed" if decision.allowed else "denied")
                        if is_scope_decision
                        else decision.legacy_label
                    ),
                    decision=decision,
                    reason=decision.reason,
                )
            return (
                self._web_post_policy_allows(action)
                and reviewed.decision == "ASK_HUMAN"
            )
        except (ValueError, TypeError):
            return False

    def _maybe_decide_via_console(self, request: ApprovalRequest) -> None:
        """`hitl.allow_console_decision`이 true일 때만 콘솔로 승인/거절을 받는다.

        기본값(false)에서는 이 메서드가 아무 것도 하지 않고 요청을
        `pending`으로 남긴다. 콘솔 결정이 있어도, 실제 실행 여부는
        `execute_after_approval` config와
        `ApprovalWorkflow.is_approved_for_execution()`이 모두
        허용해야만 검토 대상이 된다 — 이 메서드 자체는 실행하지
        않는다.
        """
        if not self.allow_console_decision:
            return

        approved, reason = self.hitl.ask_approval_request(request)
        decision = self.approval_workflow.decide(
            request.request_id,
            decision=DECISION_APPROVED if approved else "rejected",
            decided_by="console",
            reason=reason,
            execute_after_approval=self.execute_after_approval_config and approved,
        )
        self.state.add_approval_decision(decision)
        self.approval_store.save_decision(decision)
        action = self._pending_approval_actions.get(request.request_id)
        if action is not None:
            self._audit_action(
                action,
                stage="approval_decision",
                outcome=decision.outcome.value,
                decision=decision,
                reason=decision.reason,
                approval_request_id=request.request_id,
                approval_status=request.status,
                principal_ref=request.principal_ref,
            )

        self._maybe_execute_approved_request(request)

    def _maybe_execute_approved_request(
        self,
        request: ApprovalRequest,
        *,
        current_principal_ref: str | None = None,
    ) -> None:
        """승인된 요청 중 opt-in 실행 조건을 만족하는 것만 1회 실행한다.

        조건(모두 만족해야 함):
        - `self.approval_workflow.is_approved_for_execution(request.request_id)`
          가 True (승인됨 + execution_allowed_after_approval=True +
          decision.execute_after_approval=True).
        - immutable decision과 현재 typed action/principal/session binding이 일치함.
        - 현재 scope와 restraint 검사를 다시 통과함.
        - exact pending action이 아직 single-use claim되지 않음.

        이 메서드가 호출되어도 위 조건을 만족하지 못하면 아무 것도
        실행하지 않는다. GET/HEAD/POST/shell 모두 같은 exact typed lifecycle을
        사용하며 blocked_or_high_risk 후보는 이 경로로도 실행되지 않는다.
        """
        action = self._pending_approval_actions.get(request.request_id)
        if action is None or request.request_id in self._consumed_approval_ids:
            return
        if not self._is_authorized_action(
            request,
            action,
            principal_ref=current_principal_ref,
        ):
            return
        if (
            action.action_type == "http_request"
            and action.method == "POST"
            and not self._is_authorized_web_post(
                request,
                action,
                principal_ref=current_principal_ref,
            )
        ):
            return
        self._execute_and_record(
            action,
            approval_request_id=request.request_id,
            evidence_context=EvidenceContext(
                session_ref=request.session_ref,
                principal_ref=current_principal_ref,
                approval_request_id=request.request_id,
            ),
        )


    def _as_finding_list(self, finding: str | list[str] | None) -> list[str]:
        """Validator가 str / list[str] / None 중 무엇을 반환하든 list[str]로 통일한다."""
        if finding is None:
            return []
        if isinstance(finding, str):
            return [finding]
        return list(finding)

    def _save_artifacts(self) -> str:
        """Save the redacted final state and render the base report before cleanup."""
        self.run_dir.mkdir(parents=True, exist_ok=True)

        self.state._known_secrets = self.evidence_store.secret_provider()
        summary = OpenEndedAssessmentSummary()
        correlation_dispatch = self.correlation_adapters.correlate(
            "http",
            self.evidence_store.effect_records(domain="http"),
            run_id=self.run_id,
            enabled=self.gateway_correlation_enabled,
            events_file=self.gateway_events_file,
            accounting_complete=self.evidence_store.accounting_complete(domain="http"),
        )
        if isinstance(correlation_dispatch.result, GatewayCorrelationSummary):
            self.last_gateway_correlation_summary = correlation_dispatch.result
        else:
            self.last_gateway_correlation_summary = GatewayCorrelationSummary(
                enabled=self.gateway_correlation_enabled,
                status=STATUS_ERROR,
                gateway_events_file=self.gateway_events_file,
                declared_action_count=len(
                    self.evidence_store.effect_records(domain="http")
                ),
                notes=[correlation_dispatch.error or "correlation adapter failed"],
            )

        final_state_dict = self.state.to_dict()
        final_state_dict["open_ended_assessment_summary"] = summary.to_dict()
        final_state_dict["gateway_correlation_summary"] = (
            self.last_gateway_correlation_summary.to_dict()
        )
        final_state_path = self.run_dir / "final_state.json"
        final_state_path.write_text(
            json.dumps(redact(final_state_dict, known_secrets=getattr(self.state, "_known_secrets", ())),
                       ensure_ascii=False, indent=2), encoding="utf-8"
        )

        report = redact_text(render_report(
                self.state,
                open_ended_assessment_summary=summary,
                gateway_correlation_summary=self.last_gateway_correlation_summary,
                known_secrets=self.state._known_secrets,
                planner_mode="offline_review",
                execution_profile=self.execution_profile,
                execution_evidence=self.evidence_store.effect_records(),
                evidence_accounting_complete=self.evidence_store.accounting_complete(),
            ), getattr(self.state, "_known_secrets", ()))
        evidence_dir = self.run_dir / "evidence"
        approvals_dir = self.run_dir / "approvals"

        print("\n=== Saved Artifacts ===")
        print(f"Evidence Directory: {evidence_dir}")
        print(f"Approvals Directory: {approvals_dir}")
        print(f"Final State: {final_state_path}")
        return report
