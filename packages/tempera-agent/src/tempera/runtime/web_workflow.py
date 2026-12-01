"""Approval-gated GET login form -> POST login -> GET list -> GET detail workflow."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from tempera.evidence.evidence_store import EvidenceContext
from tempera.executor.http_session_manager import JsonResponseSecretExtraction
from tempera.runtime.web_auth_profile import WebAuthProfile
from tempera.runtime.web_auth_workflow import (
    WebAuthAttempt,
    WebAuthPrincipalVerification,
    WebAuthSuccessCondition,
    WebAuthWorkflow,
)
from tempera.state.agent_state import ActionProposal
from tempera.state.surface_expansion import (
    SurfaceExpansionCandidate,
    response_analysis_body,
)


@dataclass
class WebWorkflowStep:
    name: str
    candidate_action: ActionProposal
    session_ref: str
    precondition: str
    step_id: str | None = None
    status: str = "pending"
    extracted_refs: dict[str, str] = field(default_factory=dict)
    evidence_event_id: str | None = None
    parent_event_id: str | None = None
    proposal_decision: str | None = None
    approval_request_id: str | None = None
    stop_reason: str | None = None


@dataclass(frozen=True)
class WebWorkflowActionOutcome:
    execution_result: Any | None = None
    evidence_event_id: str | None = None
    expansion_candidates: tuple[SurfaceExpansionCandidate, ...] = ()
    stop_reason: str | None = None


@dataclass(frozen=True)
class WebWorkflowApprovalOutcome:
    request_id: str | None = None
    stop_reason: str | None = None
    execute_immediately: bool = False


@dataclass
class WebWorkflowRun:
    login_url: str
    list_url: str
    detail_path_prefix: str
    credential_ref: str
    session_ref: str
    login_success: WebAuthSuccessCondition
    workflow_id: str | None = None
    principal_ref: str | None = None
    principal_verification: WebAuthPrincipalVerification | None = None
    auth_profile: WebAuthProfile | None = None
    additional_secret_refs: dict[str, str] = field(default_factory=dict)
    steps: list[WebWorkflowStep] = field(default_factory=list)
    extracted_refs: dict[str, str] = field(default_factory=dict)
    pending_login_attempt: WebAuthAttempt | None = None
    pending_approval_request_id: str | None = None
    stop_reason: str | None = None
    completed: bool = False


ExecuteAction = Callable[
    [
        ActionProposal,
        str | None,
        EvidenceContext,
        JsonResponseSecretExtraction | None,
    ],
    WebWorkflowActionOutcome,
]
RequestApproval = Callable[
    [ActionProposal, EvidenceContext], WebWorkflowApprovalOutcome
]


class WebWorkflow:
    """Run one narrow authenticated read workflow without bypassing Runtime gates."""

    def __init__(
        self,
        auth_workflow: WebAuthWorkflow,
        execute_action: ExecuteAction,
        request_approval: RequestApproval,
        max_steps: int = 8,
    ) -> None:
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps <= 0:
            raise ValueError("web workflow max_steps must be a positive integer")
        self.auth_workflow = auth_workflow
        self.execute_action = execute_action
        self.request_approval = request_approval
        self.max_steps = max_steps

    def start(
        self,
        *,
        login_url: str,
        list_url: str,
        detail_path_prefix: str,
        credential_ref: str,
        session_ref: str,
        login_success: WebAuthSuccessCondition,
        workflow_id: str | None = None,
        principal_ref: str | None = None,
        principal_verification: WebAuthPrincipalVerification | None = None,
        auth_profile: WebAuthProfile | None = None,
        additional_secret_refs: dict[str, str] | None = None,
    ) -> WebWorkflowRun:
        if not detail_path_prefix.startswith("/"):
            raise ValueError("detail_path_prefix must start with /")
        run = WebWorkflowRun(
            workflow_id=workflow_id,
            login_url=login_url,
            list_url=list_url,
            detail_path_prefix=detail_path_prefix,
            credential_ref=credential_ref,
            session_ref=session_ref,
            login_success=login_success,
            principal_ref=principal_ref,
            principal_verification=principal_verification,
            auth_profile=auth_profile,
            additional_secret_refs=dict(additional_secret_refs or {}),
        )
        if auth_profile is not None and auth_profile.body_kind == "json":
            try:
                attempt = self.auth_workflow.prepare_login(
                    page_url=login_url,
                    html="",
                    credential_ref=credential_ref,
                    session_ref=session_ref,
                    profile=auth_profile,
                    additional_secret_refs=run.additional_secret_refs,
                )
            except ValueError as exc:
                run.stop_reason = f"login_profile_unusable: {exc}"
                return run
            return self._start_login_submission(run, attempt, parent_event_id=None)

        if not self._reserve_step(run):
            return run
        login_form_action = self._readonly_action(
            login_url,
            session_ref,
            "Fetch the HTML login form for the approved workflow",
        )
        login_form_step = WebWorkflowStep(
            step_id=self._next_step_id(run),
            name="login_form",
            candidate_action=login_form_action,
            session_ref=session_ref,
            precondition="workflow started",
            proposal_decision="EXECUTE",
        )
        run.steps.append(login_form_step)
        outcome = self._execute(
            login_form_action,
            None,
            self._evidence_context(run, login_form_step),
        )
        if not self._complete_step(login_form_step, outcome):
            run.stop_reason = login_form_step.stop_reason
            return run

        html = response_analysis_body(outcome.execution_result)
        try:
            attempt = self.auth_workflow.prepare_login(
                page_url=login_url,
                html=html,
                credential_ref=credential_ref,
                session_ref=session_ref,
                profile=auth_profile,
                additional_secret_refs=run.additional_secret_refs,
            )
        except ValueError as exc:
            run.stop_reason = f"login_form_unusable: {exc}"
            return run

        return self._start_login_submission(
            run, attempt, parent_event_id=login_form_step.evidence_event_id
        )

    def _start_login_submission(
        self,
        run: WebWorkflowRun,
        attempt: WebAuthAttempt,
        *,
        parent_event_id: str | None,
    ) -> WebWorkflowRun:
        if not self._reserve_step(run):
            return run
        login_step = WebWorkflowStep(
            step_id=self._next_step_id(run),
            name="login_submit",
            candidate_action=attempt.action,
            session_ref=run.session_ref,
            precondition="typed auth profile and runtime-only credentials prepared",
            parent_event_id=parent_event_id,
            proposal_decision="ASK_HUMAN",
        )
        run.steps.append(login_step)
        approval = self._request_approval(
            attempt.action,
            self._evidence_context(run, login_step),
        )
        if approval.stop_reason is not None:
            login_step.status = "stopped"
            login_step.stop_reason = approval.stop_reason
            run.stop_reason = login_step.stop_reason
            return run
        if approval.execute_immediately:
            login_step.proposal_decision = "EXECUTE"
            login_outcome = self._execute(
                attempt.action,
                None,
                self._evidence_context(run, login_step),
                attempt.response_secret_extraction,
            )
            return self._continue_after_login(run, attempt, login_step, login_outcome)
        if approval.request_id is None:
            login_step.status = "stopped"
            login_step.stop_reason = "approval_request_failed"
            run.stop_reason = login_step.stop_reason
            return run
        run.pending_login_attempt = attempt
        run.pending_approval_request_id = approval.request_id
        login_step.approval_request_id = approval.request_id
        run.stop_reason = "approval_required"
        return run

    def resume(
        self, run: WebWorkflowRun, *, approval_request_id: str
    ) -> WebWorkflowRun:
        if run.completed:
            return run
        if (
            run.stop_reason != "approval_required"
            or run.pending_login_attempt is None
            or run.pending_approval_request_id != approval_request_id
        ):
            raise ValueError("workflow has no matching pending login approval")

        login_step = run.steps[-1]
        login_outcome = self._execute(
            run.pending_login_attempt.action,
            approval_request_id,
            self._evidence_context(run, login_step),
            run.pending_login_attempt.response_secret_extraction,
        )
        if login_outcome.stop_reason == "approval_required":
            return run
        return self._continue_after_login(
            run,
            run.pending_login_attempt,
            login_step,
            login_outcome,
        )

    def _continue_after_login(
        self,
        run: WebWorkflowRun,
        attempt: WebAuthAttempt,
        login_step: WebWorkflowStep,
        login_outcome: WebWorkflowActionOutcome,
    ) -> WebWorkflowRun:
        """Validate login and finish the authenticated read workflow."""
        if not self._complete_step(login_step, login_outcome):
            run.stop_reason = login_step.stop_reason
            return run
        auth_outcome = self.auth_workflow.evaluate_login(
            attempt,
            login_outcome.execution_result,
            run.login_success,
        )
        if auth_outcome.status != "authenticated":
            login_step.status = "failed"
            login_step.stop_reason = auth_outcome.reason
            run.stop_reason = f"login_{auth_outcome.status}"
            return run

        run.pending_login_attempt = None
        run.pending_approval_request_id = None
        if run.principal_verification is not None:
            return self._verify_principal(run, login_step)
        return self._continue_authenticated_reads(run, login_step.evidence_event_id)

    def _verify_principal(
        self,
        run: WebWorkflowRun,
        login_step: WebWorkflowStep,
    ) -> WebWorkflowRun:
        assert run.principal_verification is not None
        if not self._reserve_step(run):
            return run
        try:
            verification_action = self.auth_workflow.principal_verification_action(
                session_ref=run.session_ref,
                verification=run.principal_verification,
            )
        except ValueError as exc:
            run.stop_reason = f"principal_verification_unusable: {exc}"
            return run
        verification_step = WebWorkflowStep(
            step_id=self._next_step_id(run),
            name="principal_verification",
            candidate_action=verification_action,
            session_ref=run.session_ref,
            precondition="login response satisfied the configured success condition",
            parent_event_id=login_step.evidence_event_id,
            proposal_decision="EXECUTE",
        )
        run.steps.append(verification_step)
        verification_result = self._execute(
            verification_action,
            None,
            self._evidence_context(run, verification_step),
        )
        verification_step.evidence_event_id = verification_result.evidence_event_id
        if verification_result.stop_reason is not None or verification_result.execution_result is None:
            verification_step.status = "stopped"
            verification_step.stop_reason = (
                verification_result.stop_reason or "execution_result_missing"
            )
            run.stop_reason = verification_step.stop_reason
            return run
        verification_outcome = self.auth_workflow.evaluate_principal_verification(
            session_ref=run.session_ref,
            execution_result=verification_result.execution_result,
            verification=run.principal_verification,
        )
        if verification_outcome.status != "verified":
            verification_step.status = "failed"
            verification_step.stop_reason = verification_outcome.reason
            run.stop_reason = f"principal_{verification_outcome.status}"
            return run
        verification_step.status = "completed"
        return self._continue_authenticated_reads(
            run, verification_step.evidence_event_id
        )

    def _continue_authenticated_reads(
        self,
        run: WebWorkflowRun,
        parent_event_id: str | None,
    ) -> WebWorkflowRun:
        if not self._reserve_step(run):
            return run
        list_action = self._readonly_action(
            run.list_url,
            run.session_ref,
            "Fetch the authenticated workflow list",
        )
        list_step = WebWorkflowStep(
            step_id=self._next_step_id(run),
            name="list",
            candidate_action=list_action,
            session_ref=run.session_ref,
            precondition=(
                "expected principal verified"
                if run.principal_verification is not None
                else "explicit login success condition met"
            ),
            parent_event_id=parent_event_id,
            proposal_decision="EXECUTE",
        )
        run.steps.append(list_step)
        list_outcome = self._execute(
            list_action,
            None,
            self._evidence_context(run, list_step),
        )
        if not self._complete_step(list_step, list_outcome):
            run.stop_reason = list_step.stop_reason
            return run

        detail_url = self._detail_url_from_candidates(
            list_outcome.expansion_candidates,
            run.detail_path_prefix,
        )
        if detail_url is None:
            list_step.stop_reason = "detail_reference_not_found"
            run.stop_reason = "detail_reference_not_found"
            return run
        list_step.extracted_refs["detail_url"] = detail_url
        run.extracted_refs["detail_url"] = detail_url

        if not self._reserve_step(run):
            return run
        detail_action = self._readonly_action(
            detail_url,
            run.session_ref,
            "Fetch the detail URL extracted from the authenticated list",
        )
        detail_step = WebWorkflowStep(
            step_id=self._next_step_id(run),
            name="detail",
            candidate_action=detail_action,
            session_ref=run.session_ref,
            precondition="detail URL extracted from list response",
            parent_event_id=list_step.evidence_event_id,
            proposal_decision="EXECUTE",
        )
        run.steps.append(detail_step)
        detail_outcome = self._execute(
            detail_action,
            None,
            self._evidence_context(run, detail_step),
        )
        if not self._complete_step(detail_step, detail_outcome):
            run.stop_reason = detail_step.stop_reason
            return run

        run.stop_reason = None
        run.completed = True
        return run

    @staticmethod
    def _readonly_action(url: str, session_ref: str, reason: str) -> ActionProposal:
        action = ActionProposal(
            method="GET",
            url=url,
            reason=reason,
            risk="low",
            may_modify_state=False,
            session_ref=session_ref,
        )
        action.validate()
        return action

    @staticmethod
    def _complete_step(
        step: WebWorkflowStep, outcome: WebWorkflowActionOutcome
    ) -> bool:
        step.evidence_event_id = outcome.evidence_event_id
        if outcome.stop_reason is not None or outcome.execution_result is None:
            step.status = "stopped"
            step.stop_reason = outcome.stop_reason or "execution_result_missing"
            return False
        if getattr(outcome.execution_result, "error", None):
            step.status = "failed"
            step.stop_reason = "request_failed"
            return False
        step.status = "completed"
        return True

    @staticmethod
    def _next_step_id(run: WebWorkflowRun) -> str:
        return f"step_{len(run.steps) + 1:04d}"

    def _reserve_step(self, run: WebWorkflowRun) -> bool:
        if len(run.steps) < self.max_steps:
            return True
        run.stop_reason = "workflow_step_limit_reached"
        return False

    def _execute(
        self,
        action: ActionProposal,
        approval_request_id: str | None,
        context: EvidenceContext,
        response_secret_extraction: JsonResponseSecretExtraction | None = None,
    ) -> WebWorkflowActionOutcome:
        return self.execute_action(
            action,
            approval_request_id,
            context,
            response_secret_extraction,
        )

    def _request_approval(
        self,
        action: ActionProposal,
        context: EvidenceContext,
    ) -> WebWorkflowApprovalOutcome:
        return self.request_approval(action, context)

    @staticmethod
    def _evidence_context(
        run: WebWorkflowRun, step: WebWorkflowStep
    ) -> EvidenceContext:
        return EvidenceContext(
            workflow_id=run.workflow_id,
            step_id=step.step_id,
            parent_event_id=step.parent_event_id,
            session_ref=step.session_ref,
            principal_ref=run.principal_ref,
            proposal_decision=step.proposal_decision,
            approval_request_id=step.approval_request_id,
        )

    @staticmethod
    def _detail_url_from_candidates(
        candidates: tuple[SurfaceExpansionCandidate, ...], detail_path_prefix: str
    ) -> str | None:
        candidate = next(
            (
                value
                for value in candidates
                if value.source_type in {"html_link", "http_redirect"}
                and (value.endpoint is None or value.endpoint.method == "GET")
                and value.path.startswith(detail_path_prefix)
            ),
            None,
        )
        return candidate.discovered_url if candidate is not None else None
