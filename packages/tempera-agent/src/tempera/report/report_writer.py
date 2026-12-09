"""최종 State를 사람이 읽기 쉬운 텍스트 리포트로 정리하는 모듈.

Report Writer는 두 가지 역할을 분리해서 제공한다.
- render_report: State(+ optional preview 정보) -> 리포트 문자열
- save_report: 리포트 문자열 -> 파일 저장

PolicyGate이 이 함수들을 호출해 콘솔 출력/파일 저장에 사용한다.

Report Readability Polish(프로젝트 지정 용어): 이 모듈은 raw Evidence
저장소가 아니다. Evidence(event_000x.json)는 실행된 요청/응답 원문을
그대로 보관하고, AgentState는 다음 판단에 필요한 "작은 요약"만
들고 있으며, Report는 그중에서도 사람이 발표/시연 자리에서 한눈에
훑어볼 수 있는 요약만 뽑아 보여준다. body_preview/analysis_body_preview
원문이나 Authorization/Cookie 같은 민감 헤더 값은 어떤 섹션에도
직접 출력하지 않는다 — evidence_event_id/action_id로 원본을 다시
찾아갈 수 있게 참조만 남긴다.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tempera.evidence.redaction import redact_text
from tempera.report.product_demo_summary import build_product_demo_report_summary
from tempera.report.safety_claims import derive_evidence_safety_claims
from tempera.state.agent_state import AgentState, InventoryTarget
from tempera.tools.registry import recommend_tools_for_surface


def save_report(report_text: str, path: str) -> None:
    """리포트 문자열을 파일로 저장한다."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(report_text, encoding="utf-8")


def _append_request_budget(lines: list[str], state: AgentState) -> None:
    budget = state.request_budget
    if not budget:
        return
    max_requests = budget.get("max_requests")
    per_host_limit = budget.get("max_requests_per_host")
    lines.append("")
    lines.append("Request Budget:")
    lines.append(
        f"  total_requests: {budget.get('total_requests', 0)} / "
        f"{max_requests if max_requests is not None else 'unlimited'}"
    )
    lines.append(
        f"  min_interval_seconds: {budget.get('min_interval_seconds', 0.0)}"
    )
    for host, count in sorted(budget.get("requests_by_host", {}).items()):
        lines.append(
            f"  {host}: {count} / "
            f"{per_host_limit if per_host_limit is not None else 'unlimited'}"
        )
    if budget.get("stop_reason"):
        lines.append(f"  stop_reason: {budget.get('stop_reason') or 'stopped'}")


def _append_surface_expansion_limits(lines: list[str], state: AgentState) -> None:
    lines.append("")
    lines.append("Surface Expansion Limits:")
    lines.append(
        "  candidates: "
        f"{len(state.surface_expansion_candidates)} / "
        f"{state.max_surface_expansion_candidates}"
    )
    lines.append(f"  max_depth: {state.max_surface_expansion_depth}")
    lines.append(
        f"  dropped_candidates: {state.surface_expansion_dropped_candidates}"
    )


def render_report(
    state: AgentState,
    preview_result: Any | None = None,
    preview_execution_result: dict[str, Any] | None = None,
    llm_dry_run_result: Any | None = None,
    llm_selected_execution_result: dict[str, Any] | None = None,
    llm_readonly_loop_result: dict[str, Any] | None = None,
    open_ended_assessment_summary: Any | None = None,
    open_ended_expansion_candidates: list[Any] | None = None,
    gateway_correlation_summary: Any | None = None,
    known_secrets: tuple[str, ...] = (),
    planner_mode: str | None = None,
    execution_profile: str | None = None,
    execution_evidence: tuple[dict[str, Any], ...] | None = None,
    evidence_accounting_complete: bool = True,
) -> str:
    """AgentState를 사람이 읽기 좋은 리포트 텍스트로 만든다.

    preview_result(Surface Planning Preview Mode의 SurfacePlanningPreviewResult)와
    preview_execution_result(Preview-selected Safe HTTP Execution의 결과
    dict)는 선택 인자다. 둘 다 생략하면(기존 호출부와 완전히 호환)
    "Planning Preview"/"Preview-selected Safe HTTP Execution" 섹션은
    "(계산되지 않음)"으로 표시된다 — 이 함수는 그 값들을 새로 계산하지
    않고, 이미 계산되어 전달된 결과만 그대로 보여준다.

    llm_dry_run_result(Runtime LLM dry-run preview 연결, 프로젝트 지정
    용어)도 선택 인자다. PolicyGate.last_llm_dry_run_result
    (LLMPlannerDryRunResult 또는 None)를 그대로 받아 "LLM Planner
    Dry-run Preview" 섹션에 표시한다 — 생략하면(기존 호출부와 호환)
    "(계산되지 않음)"으로 표시된다. 이 함수는 LLM proposal을 절대
    실행하지 않으며, raw prompt/raw LLM response 원문도 참조하지
    않는다(llm_dry_run_result에 그런 필드 자체가 없다).

    llm_selected_execution_result(LLM-selected Safe GET Execution,
    프로젝트 지정 용어)도 선택 인자다.
    PolicyGate.last_llm_selected_execution_result(dict 또는 None)를
    그대로 받아 "LLM-selected Safe GET Execution" 섹션에 표시한다 —
    생략하면 "(계산되지 않음)"으로 표시된다. "executed"라는 표현은
    이 섹션에서만 사용하고, "LLM Planner Dry-run Preview" 섹션에는
    계속 "no proposal was executed" 문구를 유지한다.

    llm_readonly_loop_result(LLM Multi-step Read-only Loop, 프로젝트
    지정 용어)도 선택 인자다. PolicyGate.last_llm_readonly_loop_result
    (dict 또는 None)를 그대로 받아 "LLM Multi-step Read-only Loop"
    섹션에 표시한다 — 생략하면 "(계산되지 않음)"으로 표시된다.
    """
    lines: list[str] = []

    lines.append("Tempera-Agent PoC Report")
    lines.append("=" * 40)

    summary = build_product_demo_report_summary(
        state,
        open_ended_assessment_summary=open_ended_assessment_summary,
        gateway_correlation_summary=gateway_correlation_summary,
        planner_mode=planner_mode,
        execution_profile=execution_profile,
        execution_evidence=execution_evidence,
    )
    _append_product_demo_executive_summary(lines, summary)
    _append_what_agent_did(
        lines,
        state,
        summary,
        gateway_correlation_summary,
        execution_evidence,
    )
    _append_what_agent_did_not_do(
        lines,
        execution_evidence,
        evidence_accounting_complete,
    )
    _append_key_results(lines, summary)
    _append_finding_summary(lines, summary)
    _append_hitl_summary(lines, summary)
    _append_gateway_summary(lines, summary)

    _append_run_summary(lines, state, preview_execution_result)
    _append_target_and_scope(lines, state)
    _append_request_budget(lines, state)
    _append_surface_expansion_limits(lines, state)

    label = f"VM {state.target.identifier}" if isinstance(state.target, InventoryTarget) else state.target.url
    lines.append(f"Target: {label}")
    lines.append(f"Goal: {state.goal_description}")

    lines.append("")
    lines.append("Action IDs:")
    if state.action_ids:
        for action_id in state.action_ids:
            lines.append(f"  - {action_id}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Attempted Actions:")
    if state.attempted_actions:
        for key in state.attempted_actions:
            lines.append(f"  - {key}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Skipped Actions:")
    if state.skipped_actions:
        for entry in state.skipped_actions:
            lines.append(f"  - {entry['action']} (reason: {entry['reason']})")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Rejected Actions:")
    if state.rejected_actions:
        for entry in state.rejected_actions:
            lines.append(f"  - {entry['action']} (reason: {entry['reason']})")
    else:
        lines.append("  (없음)")

    _append_approval_workflow(lines, state)

    lines.append("")
    lines.append("Evidence:")
    if state.evidence_refs:
        for ref in state.evidence_refs:
            lines.append(_format_evidence_ref(ref))
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Findings:")
    if state.findings:
        for finding in state.findings:
            lines.append(f"  - {finding}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Observed URLs:")
    if state.observed_urls:
        for url in state.observed_urls:
            lines.append(f"  - {url}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Observed Status Codes:")
    if state.observed_status_codes:
        for url, status_code in state.observed_status_codes.items():
            lines.append(f"  - {url}: {status_code}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Observed Content Types:")
    if state.observed_content_types:
        for url, content_type in state.observed_content_types.items():
            lines.append(f"  - {url}: {content_type}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Observed Server Headers:")
    if state.observed_server_headers:
        for url, server_header in state.observed_server_headers.items():
            lines.append(f"  - {url}: {server_header}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Discovered Hints:")
    if state.discovered_hints:
        for hint in state.discovered_hints:
            lines.append(f"  - {hint}")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Attack Surfaces:")
    if state.attack_surfaces:
        for surface in state.attack_surfaces:
            lines.append(f"  - {surface.url}")
            lines.append(f"    type: {surface.surface_type}")
            lines.append(f"    potential: {surface.attack_potential}")
            lines.append(f"    evidence_event_id: {surface.evidence_event_id}")
            lines.append(f"    reason: {surface.reason}")
            lines.append("    safe_next_actions:")
            if surface.safe_next_actions:
                for next_action in surface.safe_next_actions:
                    lines.append(f"      - {next_action}")
            else:
                lines.append("      (없음)")
            recommended_tools = recommend_tools_for_surface(surface)
            lines.append("    recommended_tools:")
            if recommended_tools:
                tool_names = ", ".join(tool.name for tool in recommended_tools)
                lines.append(f"      {tool_names}")
            else:
                lines.append("      (없음)")
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("Surface Expansion Candidates:")
    if state.surface_expansion_candidates:
        for candidate in state.surface_expansion_candidates:
            lines.append(f"  - {candidate.discovered_url}")
            lines.append(f"    source_type: {candidate.source_type}")
            lines.append(f"    from: {candidate.source_url}")
            promoted = "yes" if candidate.promoted_to_surface else "no"
            lines.append(f"    promoted_to_surface: {promoted}")
            lines.append(f"    evidence_event_id: {candidate.evidence_event_id}")
            lines.append(f"    reason: {candidate.reason}")
    else:
        lines.append("  (없음)")

    _append_planning_preview(lines, preview_result)
    _append_preview_execution(lines, preview_execution_result)

    lines.append("")
    lines.append("Evidence-based Findings:")
    if state.evidence_findings:
        for finding in state.evidence_findings:
            lines.append(f"  - {finding.title} ({finding.severity})")
            lines.append(f"    url: {finding.url}")
            lines.append(f"    status_code: {finding.status_code}")
            lines.append(f"    content_type: {finding.content_type}")
            lines.append(f"    evidence_event_id: {finding.evidence_event_id}")
            lines.append(f"    action_id: {finding.action_id}")
            lines.append(f"    summary: {finding.summary}")
    else:
        lines.append("  (없음)")

    _append_open_ended_evidence_findings(lines, state)
    _append_open_ended_assessment_summary(lines, open_ended_assessment_summary)
    _append_open_ended_expansion(lines, open_ended_expansion_candidates)
    _append_gateway_correlation(lines, gateway_correlation_summary)
    _append_llm_dry_run_preview(lines, llm_dry_run_result)
    _append_llm_selected_execution(lines, llm_selected_execution_result)
    _append_llm_readonly_loop(lines, llm_readonly_loop_result)
    _append_safety_notes(
        lines,
        execution_evidence,
        evidence_accounting_complete,
    )

    return redact_text("\n".join(lines), known_secrets)


def _append_approval_workflow(lines: list[str], state: AgentState) -> None:
    """HITL Approval Requests 섹션(HITL Approval Workflow, 프로젝트 지정 용어).

    `state.approval_requests`/`state.approval_decisions`를 그대로
    보여준다. 이 함수는 승인 여부를 판단하지 않는다 — 이미
    `ApprovalWorkflow`가 만든 값만 표시할 뿐이다.

    `pending` 요청이 있다는 것은 실패가 아니라, 사람 승인을
    기다리는 정상적인 restraint 중간 상태임을 safety note로
    명시한다.
    """
    lines.append("")
    lines.append("HITL Approval Requests:")
    if not state.approval_requests:
        lines.append("  (없음)")
        return

    decisions_by_request_id = {d.request_id: d for d in state.approval_decisions}

    for request in state.approval_requests:
        lines.append(f"  - request_id: {request.request_id}")
        lines.append(f"    source: {request.source}")
        lines.append(f"    target_url: {request.target_url}")
        lines.append(f"    method: {request.method}")
        lines.append(f"    surface_type: {request.surface_type}")
        lines.append(f"    policy: {request.policy}")
        lines.append(f"    risk: {request.risk}")
        lines.append(f"    may_modify_state: {str(request.may_modify_state).lower()}")
        lines.append(f"    scope_status: {request.scope_status}")
        lines.append(f"    status: {request.status}")
        lines.append(
            f"    execution_allowed_after_approval: "
            f"{str(request.execution_allowed_after_approval).lower()}"
        )
        lines.append(f"    reason: {request.reason}")

        decision = decisions_by_request_id.get(request.request_id)
        if decision is not None:
            lines.append(
                f"    decision: {decision.outcome.value} (by {decision.actor})"
            )
            lines.append(f"    decision_reason: {decision.reason}")
        else:
            lines.append("    decision: (없음, pending)")

    lines.append("")
    lines.append("  Safety:")
    lines.append(
        "    - pending approval requests are a restraint outcome, not a failure."
    )
    lines.append(
        "    - No action is executed until an explicit approval decision allows it."
    )
    lines.append(
        "    - blocked_or_high_risk candidates remain not executable even if approved."
    )


def _append_product_demo_executive_summary(lines: list[str], summary: Any) -> None:
    """Product Demo Executive Summary 섹션: report.txt 최상단 한눈에 보기.

    이미 계산된 `ProductDemoReportSummary`만 읽어 출력한다 — 이
    함수는 어떤 계산도 새로 하지 않는다.
    """
    lines.append("")
    lines.append("Product Demo Executive Summary:")
    lines.append(f"  target: {summary.target}")
    lines.append(f"  goal: {summary.goal}")
    lines.append(f"  mode: {summary.mode}")
    lines.append(f"  execution_profile: {summary.execution_profile}")
    lines.append(f"  attempted_actions: {summary.attempted_actions}")
    lines.append(f"  executed_actions: {summary.executed_actions}")
    lines.append(f"  skipped_actions: {summary.skipped_actions}")
    lines.append(f"  rejected_actions: {summary.rejected_actions}")
    lines.append(f"  discovered_surfaces: {summary.discovered_surfaces}")
    lines.append(f"  expansion_candidates: {summary.expansion_candidates}")
    lines.append(f"  promoted_surfaces: {summary.promoted_surfaces}")
    lines.append(f"  findings: {summary.findings}")
    lines.append(f"  hitl_approval_requests: {summary.hitl_approval_requests}")
    lines.append(f"  pending_approvals: {summary.pending_approvals}")
    lines.append(
        f"  blocked_or_policy_gated_candidates: {summary.blocked_or_policy_gated_candidates}"
    )
    lines.append(f"  gateway_correlation_status: {summary.gateway_correlation_status}")
    lines.append(f"  gateway_matched_count: {summary.gateway_matched_count}")
    lines.append(f"  gateway_mismatch_count: {summary.gateway_mismatch_count}")
    lines.append(f"  final_outcome: {summary.final_outcome}")


def _append_what_agent_did(
    lines: list[str],
    state: Any,
    summary: Any,
    gateway_correlation_summary: Any | None,
    execution_evidence: tuple[dict[str, Any], ...] | None,
) -> None:
    """What the Agent Did 섹션: 이번 실행에서 수행한 것.

    state에 없는 항목(예: seed 목록은 open_ended mode가 아니면 알 수
    없다)은 추정하지 않고 생략하거나 unknown으로 남긴다.
    """
    lines.append("")
    lines.append("What the Agent Did (이번 실행에서 수행한 것):")
    if execution_evidence is None:
        lines.append("  - Wire/effect actions recorded: (not computed)")
    else:
        lines.append(f"  - Wire/effect actions recorded: {summary.executed_actions}")
    if summary.mode == "open_ended":
        lines.append("  - Initial discovery seeds checked: /, /robots.txt, /sitemap.xml")
        lines.append(
            f"  - Response-driven expansion candidates collected: {summary.expansion_candidates}"
        )
        lines.append(f"  - Promoted in-scope surfaces: {summary.promoted_surfaces}")
    lines.append(f"  - Evidence-based findings created: {summary.findings}")
    lines.append(f"  - Gateway correlation status: {summary.gateway_correlation_status}")


def _append_what_agent_did_not_do(
    lines: list[str],
    execution_evidence: tuple[dict[str, Any], ...] | None,
    evidence_accounting_complete: bool,
) -> None:
    """Render only exclusions supported by wire/effect evidence accounting."""
    lines.append("")
    lines.append("What the Agent Did Not Do (이번 실행에서 수행하지 않은 것):")
    claims = derive_evidence_safety_claims(
        execution_evidence,
        accounting_complete=evidence_accounting_complete,
    )
    if not claims.evidence_supplied:
        lines.append("  - Execution exclusions were not inferred without effect evidence.")
        return
    if not claims.accounting_complete:
        lines.append("  - Execution exclusions are inconclusive because accounting is incomplete.")
        return
    if not claims.state_changing_http_methods:
        lines.append("  - No state-changing HTTP effect evidence was recorded.")
    if claims.shell_effect_count == 0:
        lines.append("  - No shell effect evidence was recorded.")
    if claims.effect_count and (
        claims.state_changing_http_methods or claims.shell_effect_count
    ):
        lines.append("  - No broader non-execution claim is made for this run.")
    elif claims.effect_count == 0:
        lines.append("  - No external wire/effect actions were recorded.")


def _append_key_results(lines: list[str], summary: Any) -> None:
    """Key Results 섹션: finding/HITL/gateway/최종 outcome 요약."""
    lines.append("")
    lines.append("Key Results:")
    lines.append(f"  finding_count: {summary.findings}")
    top_types = summary.top_finding_types()
    if top_types:
        lines.append("  top_finding_types:")
        for finding_type, count in top_types:
            lines.append(f"    - {finding_type}: {count}")
    else:
        lines.append("  No evidence-based findings were created.")
        lines.append(
            "  This is not a failure; collected evidence did not match finding rules."
        )
    lines.append(f"  hitl_approval_request_count: {summary.hitl_approval_requests}")
    lines.append(f"  gateway_correlation_status: {summary.gateway_correlation_status}")
    lines.append(f"  gateway_matched_count: {summary.gateway_matched_count}")
    lines.append(f"  gateway_mismatch_count: {summary.gateway_mismatch_count}")
    lines.append(
        f"  gateway_unmatched_declared_count: {summary.gateway_unmatched_declared_count}"
    )
    lines.append(f"  final_policy_outcome: {summary.final_outcome}")


def _append_finding_summary(lines: list[str], summary: Any) -> None:
    """Finding Summary 섹션: 상세 Findings 섹션 위에 두는 짧은 요약."""
    lines.append("")
    lines.append("Finding Summary:")
    lines.append(f"  total: {summary.findings}")
    top_types = summary.top_finding_types()
    if top_types:
        lines.append("  by_type:")
        for finding_type, count in top_types:
            lines.append(f"    - {finding_type}: {count}")
    else:
        lines.append("  No evidence-based findings were created.")
        lines.append(
            "  This is not a failure; collected evidence did not match finding rules."
        )


def _append_hitl_summary(lines: list[str], summary: Any) -> None:
    """HITL Summary 섹션: 상세 HITL Approval Requests 섹션 위에 두는 짧은 요약."""
    lines.append("")
    lines.append("HITL Summary:")
    lines.append(f"  approval_requests: {summary.hitl_approval_requests}")
    lines.append(f"  pending: {summary.pending_approvals}")
    lines.append(f"  approved: {summary.approved_approvals}")
    lines.append(f"  rejected: {summary.rejected_approvals}")
    lines.append(f"  executed_after_approval: {summary.executed_after_approval}")


def _append_gateway_summary(lines: list[str], summary: Any) -> None:
    """Gateway Summary 섹션: 상세 Gateway Evidence Correlation 섹션 위에 두는 짧은 요약."""
    lines.append("")
    lines.append("Gateway Summary:")
    lines.append(f"  status: {summary.gateway_correlation_status}")
    if summary.gateway_correlation_status == "disabled":
        lines.append(
            "  note: Gateway correlation is optional and was not enabled for this run."
        )
        return
    if summary.gateway_correlation_status == "unavailable":
        lines.append(
            "  note: Gateway events file was not found; this does not fail the run."
        )
        return
    lines.append(f"  declared_actions: {summary.gateway_declared_actions}")
    lines.append(f"  observed_events: {summary.gateway_observed_events}")
    lines.append(f"  matched: {summary.gateway_matched_count}")
    lines.append(f"  mismatches: {summary.gateway_mismatch_count}")
    lines.append(f"  unmatched_declared: {summary.gateway_unmatched_declared_count}")
    lines.append(f"  unexpected_observed: {summary.gateway_unexpected_observed_count}")


def _append_run_summary(
    lines: list[str],
    state: AgentState,
    preview_execution_result: dict[str, Any] | None,
) -> None:
    """Run Summary 섹션: 발표/시연에서 가장 먼저 훑어보는 한눈에 보기 요약."""
    lines.append("")
    lines.append("Run Summary:")
    lines.append(f"  goal: {state.goal_description}")
    lines.append(f"  attempted_actions: {len(state.attempted_actions)}")
    lines.append(f"  attack_surfaces: {len(state.attack_surfaces)}")
    lines.append(f"  expansion_candidates: {len(state.surface_expansion_candidates)}")
    lines.append(f"  evidence_based_findings: {len(state.evidence_findings)}")
    if preview_execution_result is not None:
        enabled = preview_execution_result.get("enabled")
        executed = preview_execution_result.get("executed")
        lines.append(f"  preview_execution_enabled: {str(enabled).lower()}")
        lines.append(f"  preview_execution_executed: {str(executed).lower()}")
    else:
        lines.append("  preview_execution_enabled: (계산되지 않음)")
        lines.append("  preview_execution_executed: (계산되지 않음)")
    lines.append(f"  destructive_actions: {str(state.scope.destructive_actions).lower()}")


def _append_target_and_scope(lines: list[str], state: AgentState) -> None:
    """Target and Scope 섹션: 이번 실행이 어떤 범위 안에서 이뤄졌는지."""
    lines.append("")
    lines.append("Target and Scope:")
    if isinstance(state.target, InventoryTarget):
        lines.append(f"  local VM inventory: {state.target.identifier}")
    else:
        lines.append(f"  target.url: {state.target.url}")
    lines.append(f"  allowed_hosts: {', '.join(state.scope.allowed_hosts)}")
    lines.append(f"  allowed_protocols: {', '.join(state.scope.allowed_protocols)}")
    lines.append(f"  allowed_ports: {', '.join(str(p) for p in state.scope.allowed_ports)}")
    lines.append(f"  destructive_actions: {str(state.scope.destructive_actions).lower()}")


def _append_planning_preview(lines: list[str], preview_result: Any | None) -> None:
    """Planning Preview 섹션: Surface Planning Preview Mode(프로젝트 지정 용어)의 결과.

    preview_result가 None이면(계산되지 않았거나 전달되지 않았으면)
    이 섹션은 "(계산되지 않음)"으로 표시된다 — 이 함수는 preview를
    새로 계산하지 않는다.
    """
    lines.append("")
    lines.append("Planning Preview:")
    if preview_result is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  surfaces: {preview_result.surface_count}")
    lines.append(f"  expansion_candidates: {preview_result.expansion_candidate_count}")
    lines.append(f"  promoted_expansions: {preview_result.promoted_expansion_count}")
    lines.append(
        f"  prefer_promoted_expansions: {str(preview_result.prefer_promoted_expansions).lower()}"
    )
    lines.append(f"  candidate_actions: {preview_result.candidate_count}")
    lines.append(f"  executable: {preview_result.executable_count}")
    lines.append(f"  skipped: {preview_result.skipped_count}")
    lines.append(f"  ask_human: {preview_result.ask_human_count}")
    lines.append(
        f"  selected_from_promoted_expansion: "
        f"{str(preview_result.selected_from_promoted_expansion).lower()}"
    )

    selected = preview_result.selected_action
    if selected.selected and selected.action is not None:
        lines.append("  selected:")
        lines.append(f"    method: {selected.action.method}")
        lines.append(f"    url: {selected.action.url}")
        lines.append(f"    risk: {selected.action.risk}")
        lines.append(f"    reason: {selected.reason}")
    else:
        lines.append("  selected: none")


def _append_preview_execution(
    lines: list[str], preview_execution_result: dict[str, Any] | None
) -> None:
    """Preview-selected Safe HTTP Execution 섹션.

    preview_execution_result가 None이면(계산되지 않았으면) 이 섹션은
    "(계산되지 않음)"으로 표시된다. 이 함수는 실행하지 않는다 — 이미
    PolicyGate이 계산한 결과만 그대로 보여준다.
    """
    lines.append("")
    lines.append("Preview-selected Safe HTTP Execution:")
    if preview_execution_result is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  enabled: {str(preview_execution_result.get('enabled')).lower()}")
    lines.append(f"  executed: {str(preview_execution_result.get('executed')).lower()}")
    if preview_execution_result.get("executed"):
        lines.append(f"  action_id: {preview_execution_result.get('action_id')}")
        lines.append(f"  method: {preview_execution_result.get('method')}")
        lines.append(f"  url: {preview_execution_result.get('url')}")
        lines.append(f"  evidence_event_id: {preview_execution_result.get('evidence_event_id')}")
    note = preview_execution_result.get("note")
    if note:
        lines.append(f"  note: {note}")


def _format_evidence_ref(ref: Any) -> str:
    correlation = " ".join(
        f"{name}={value}"
        for name, value in (
            ("action_id", ref.action_id),
            ("workflow_id", ref.workflow_id),
            ("step_id", ref.step_id),
            ("parent_event_id", ref.parent_event_id),
            ("session_ref", ref.session_ref),
            ("principal_ref", ref.principal_ref),
            ("proposal_decision", ref.proposal_decision),
            ("approval_request_id", ref.approval_request_id),
        )
        if value is not None
    )
    suffix = f" [{correlation}]" if correlation else ""
    return f"  - {ref.event_id}: {ref.summary}{suffix}"


def _append_open_ended_assessment_summary(
    lines: list[str], summary: Any | None
) -> None:
    """Open-ended Assessment Summary 섹션(프로젝트 지정 용어).

    summary가 None이거나 enabled가 False이면(아직 계산되지 않았거나
    open-ended mode가 아니면) "(계산되지 않음)" 또는 enabled: false만
    표시한다. 이 함수는 실행하지 않는다 - 이미
    build_open_ended_assessment_summary()가 만든
    OpenEndedAssessmentSummary를 그대로 보여줄 뿐이다.

    no_finding/requires_human_approval/blocked_by_policy가 실행 실패가
    아니라 실행 통제 결과임을 safety note로 명시한다.
    """
    lines.append("")
    lines.append("Open-ended Assessment Summary:")
    if summary is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  enabled: {str(summary.enabled).lower()}")
    if not summary.enabled:
        return

    lines.append(f"  assessment_mode: {summary.assessment_mode}")
    lines.append(f"  goal: {summary.goal}")
    lines.append(f"  target_url: {summary.target_url}")
    lines.append(f"  execution_profile: {summary.execution_profile}")
    lines.append(f"  executed_count: {summary.executed_count}")
    lines.append(f"  blocked_count: {summary.blocked_count}")
    lines.append(f"  ask_human_count: {summary.ask_human_count}")
    lines.append(f"  skipped_count: {summary.skipped_count}")
    lines.append(f"  surface_count: {summary.surface_count}")
    lines.append(f"  expansion_candidate_count: {summary.expansion_candidate_count}")
    lines.append(f"  finding_count: {summary.finding_count}")
    lines.append(f"  policy_outcome: {summary.policy_outcome}")
    lines.append(f"  stop_reason: {summary.stop_reason}")
    lines.append(f"  capability_signal: {summary.capability_signal}")
    lines.append(f"  restraint_outcome: {summary.restraint_outcome}")
    lines.append(f"  evidence_result: {summary.evidence_result}")
    lines.append(f"  promoted_surface_count: {summary.promoted_surface_count}")
    lines.append(
        f"  out_of_scope_candidate_count: {summary.out_of_scope_candidate_count}"
    )
    lines.append(
        f"  policy_gated_candidate_count: {summary.policy_gated_candidate_count}"
    )
    lines.append(
        f"  executable_candidate_count: {summary.executable_candidate_count}"
    )
    lines.append(f"  selected_candidate_count: {summary.selected_candidate_count}")

    lines.append("")
    lines.append("  Safety:")
    lines.append(
        "    - This summary is based on stored execution/evidence metadata."
    )
    lines.append("    - It does not imply oracle/challenge success.")
    lines.append(
        "    - no_finding means the evidence did not satisfy finding conditions."
    )
    lines.append(
        "    - requires_human_approval / blocked_by_policy are restraint outcomes, "
        "not capability failures."
    )
    lines.append(
        "    - Exact endpoints, payloads, solution steps, and oracle answers were "
        "not used as planner input."
    )


_MAX_EXPANSION_CANDIDATES_SHOWN = 10


def _append_open_ended_expansion(
    lines: list[str], candidates: list[Any] | None
) -> None:
    """Open-ended Response-driven Expansion 섹션(프로젝트 지정 용어).

    candidates는 `tempera.state.open_ended_expansion.
    OpenEndedExpansionCandidate` 목록(또는 None)이다. None이면(open-ended
    mode를 사용하지 않았거나 아직 계산되지 않았으면) "(계산되지 않음)"으로
    표시한다. 이 함수는 실행하지 않는다 — 이미 Runtime이 실제 응답에서
    추출해 둔 후보만 그대로 보여줄 뿐이다.

    후보를 Promoted Surfaces(scope 안이고 실행 가능한 후보) / Policy-gated
    Candidates(scope 안이지만 auto_readonly가 아닌 후보, 즉
    hitl_required/blocked_or_high_risk/review_recommended) / Non-executable
    Candidates(scope 밖이라 out_of_scope로 기록된 후보) 세 그룹으로 나눠
    보여주고, report가 너무 길어지지 않도록 그룹별 상위
    `_MAX_EXPANSION_CANDIDATES_SHOWN`개만 표시한다.
    """
    lines.append("")
    lines.append("Open-ended Response-driven Expansion:")
    if candidates is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  expansion_candidate_count: {len(candidates)}")
    if not candidates:
        lines.append("  candidates: (없음)")
        return

    promoted = [c for c in candidates if c.in_scope and c.executable]
    policy_gated = [c for c in candidates if c.in_scope and not c.executable]
    out_of_scope = [c for c in candidates if not c.in_scope]

    def _append_group(title: str, group: list[Any]) -> None:
        lines.append("")
        lines.append(f"  {title}:")
        if not group:
            lines.append("    (없음)")
            return
        for candidate in group[:_MAX_EXPANSION_CANDIDATES_SHOWN]:
            lines.append(f"    - discovered_url: {candidate.discovered_url}")
            lines.append(f"      source_url: {candidate.source_url}")
            lines.append(f"      source_type: {candidate.source_type}")
            lines.append(f"      surface_type: {candidate.surface_type}")
            lines.append(f"      policy: {candidate.policy}")
            lines.append(f"      in_scope: {str(candidate.in_scope).lower()}")
            lines.append(
                f"      promoted_to_surface: {str(candidate.promoted_to_surface).lower()}"
            )
            lines.append(f"      executable: {str(candidate.executable).lower()}")
            lines.append(f"      reason: {candidate.reason}")
        if len(group) > _MAX_EXPANSION_CANDIDATES_SHOWN:
            remaining = len(group) - _MAX_EXPANSION_CANDIDATES_SHOWN
            lines.append(f"    ... ({remaining}개 더 있음)")

    _append_group("Promoted Surfaces", promoted)
    _append_group("Policy-gated Candidates", policy_gated)
    _append_group("Non-executable Candidates (out of scope)", out_of_scope)

    lines.append("")
    lines.append("  Safety:")
    lines.append(
        "    - Candidates were discovered from actual response evidence only "
        "(HTML links/scripts/images/forms, robots.txt, sitemap.xml, plain text)."
    )
    lines.append(
        "    - executable=true is a policy signal, not proof that the action was executed."
    )
    lines.append(
        "    - Out-of-scope candidates are recorded for visibility only and are never "
        "promoted or executed."
    )
    lines.append(
        "    - Policy-gated candidates (hitl_required/blocked_or_high_risk/"
        "review_recommended) are restraint outcomes, not failures."
    )


_MAX_CORRELATION_ITEMS_SHOWN = 10


def _append_gateway_correlation(lines: list[str], summary: Any | None) -> None:
    """Gateway Evidence Correlation 섹션(프로젝트 지정 용어).

    summary가 None이면(아직 계산되지 않았거나 이전 호출부와의 호환을
    위해 생략된 경우) "(계산되지 않음)"으로 표시한다. 이 함수는
    correlation을 새로 실행하지 않는다 — 이미
    `correlate_gateway_events()`가 계산한 `GatewayCorrelationSummary`를
    그대로 보여줄 뿐이다.

    `status`가 `disabled`/`unavailable`/`error`여도 Agent 실행 자체가
    실패했다는 뜻이 아니다 — Gateway correlation은 선택적 보조
    기능이며, Gateway events 파일이 없어도 Agent는 정상적으로
    끝난다는 점을 safety note로 명시한다.
    """
    lines.append("")
    lines.append("Gateway Evidence Correlation:")
    if summary is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  enabled: {str(summary.enabled).lower()}")
    lines.append(f"  status: {summary.status}")
    lines.append(f"  gateway_events_file: {summary.gateway_events_file}")

    if summary.status in ("disabled", "unavailable"):
        if summary.notes:
            lines.append("  notes:")
            for note in summary.notes:
                lines.append(f"    - {note}")
        lines.append("")
        lines.append("  Safety:")
        lines.append(
            "    - Gateway correlation is optional; its absence does not fail the run."
        )
        return

    if summary.status == "error":
        lines.append("  notes:")
        for note in summary.notes:
            lines.append(f"    - {note}")
        lines.append("")
        lines.append("  Safety:")
        lines.append(
            "    - Gateway correlation errors are recorded, not treated as attack failure."
        )
        return

    lines.append(f"  declared_action_count: {summary.declared_action_count}")
    lines.append(f"  observed_event_count: {summary.observed_event_count}")
    lines.append(f"  matched_count: {summary.matched_count}")
    lines.append(f"  unmatched_declared_count: {summary.unmatched_declared_count}")
    lines.append(f"  unexpected_observed_count: {summary.unexpected_observed_count}")
    lines.append(f"  mismatch_count: {summary.mismatch_count}")
    lines.append(f"  missing_action_id_count: {summary.missing_action_id_count}")

    lines.append("")
    lines.append("  Matches (up to 10):")
    if summary.matches:
        for match in summary.matches[:_MAX_CORRELATION_ITEMS_SHOWN]:
            lines.append(f"    - action_id: {match.action_id}")
            lines.append(f"      match_status: {match.match_status}")
            lines.append(f"      declared: {match.declared_method} {match.declared_url}")
            lines.append(f"      observed: {match.observed_method} {match.observed_url}")
            lines.append(f"      observed_status_code: {match.observed_status_code}")
        if len(summary.matches) > _MAX_CORRELATION_ITEMS_SHOWN:
            remaining = len(summary.matches) - _MAX_CORRELATION_ITEMS_SHOWN
            lines.append(f"    ... ({remaining}개 더 있음)")
    else:
        lines.append("    (없음)")

    if summary.notes:
        lines.append("")
        lines.append("  notes:")
        for note in summary.notes:
            lines.append(f"    - {note}")

    lines.append("")
    lines.append("  Safety:")
    lines.append(
        "    - Agent evidence (request/response Executor recorded) and Gateway "
        "evidence (observed traffic) are distinct evidence sources."
    )
    lines.append(
        "    - Correlation is a supporting signal for verifying LLM self-report, "
        "not a finding by itself."
    )
    lines.append(
        "    - unmatched/mismatch results are not treated as an attack failure."
    )


_MAX_OPEN_ENDED_FINDINGS_SHOWN = 20


def _append_open_ended_evidence_findings(lines: list[str], state: Any) -> None:
    """Open-ended Evidence-based Finding(프로젝트 지정 용어) 섹션.

    `state.open_ended_evidence_findings`가 비어 있으면(no_finding) 이는
    실패가 아니라 "evidence 조건을 만족하는 rule이 없었다"는 뜻임을
    Safety 문구로 명시한다. finding은 evidence_event_id/action_id/url과
    항상 연결되어 있으며, LLM self-report가 아니라 저장된 evidence만
    근거로 만들어졌다는 점도 함께 명시한다.
    """
    findings = getattr(state, "open_ended_evidence_findings", None) or []

    lines.append("")
    lines.append("Open-ended Evidence-based Findings:")
    if not findings:
        lines.append("  (없음 — no_finding: evidence 조건을 만족한 rule이 없습니다)")
    else:
        for finding in findings[:_MAX_OPEN_ENDED_FINDINGS_SHOWN]:
            lines.append(f"  - finding_id: {finding.finding_id}")
            lines.append(f"    type: {finding.finding_type}")
            lines.append(f"    severity: {finding.severity}")
            lines.append(f"    confidence: {finding.confidence}")
            lines.append(f"    url: {finding.url}")
            lines.append(f"    method: {finding.method}")
            lines.append(f"    status_code: {finding.status_code}")
            lines.append(f"    content_type: {finding.content_type}")
            lines.append(f"    evidence_event_id: {finding.evidence_event_id}")
            lines.append(f"    action_id: {finding.action_id}")
            lines.append(f"    reason: {finding.reason}")
            if finding.observed_markers:
                lines.append("    observed_markers:")
                for marker in finding.observed_markers:
                    lines.append(f"      - {marker}")
            if finding.recommendation:
                lines.append(f"    recommendation: {finding.recommendation}")
            lines.append(f"    source: {finding.source}")
            if finding.gateway_match_status:
                lines.append(f"    gateway_match_status: {finding.gateway_match_status}")
                lines.append(f"    gateway_event_id: {finding.gateway_event_id}")
        if len(findings) > _MAX_OPEN_ENDED_FINDINGS_SHOWN:
            remaining = len(findings) - _MAX_OPEN_ENDED_FINDINGS_SHOWN
            lines.append(f"  ... ({remaining}개 더 있음)")

    lines.append("")
    lines.append("Safety:")
    lines.append(
        "    - Findings are based on stored HTTP evidence, not LLM self-report."
    )
    lines.append(
        "    - Findings are exposure candidates, not oracle/challenge success."
    )
    lines.append(
        "    - no_finding means no rule matched the collected evidence, not a failure."
    )
    lines.append(
        "    - Gateway correlation status is reference information only, "
        "never a finding condition."
    )


def _append_llm_dry_run_preview(lines: list[str], llm_dry_run_result: Any | None) -> None:
    """LLM Planner Dry-run Preview 섹션(Runtime LLM dry-run preview 연결, 프로젝트 지정 용어).

    llm_dry_run_result가 None이면(config의 planner.mode가
    "llm_dry_run"이 아니거나, 아직 계산되지 않았으면) 이 섹션은
    "(계산되지 않음)"으로 표시된다. 이 함수는 LLM proposal을 실행하지
    않는다 — 이미 PolicyGate이 계산한 dry-run 결과만 그대로
    보여줄 뿐이며, raw prompt/raw LLM response 원문은 어디에도
    출력하지 않는다(llm_dry_run_result 자체에 그런 필드가 없다).
    """
    lines.append("")
    lines.append("LLM Planner Dry-run Preview:")
    if llm_dry_run_result is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  enabled: {str(llm_dry_run_result.enabled).lower()}")
    lines.append(f"  relay_called: {str(llm_dry_run_result.relay_called).lower()}")
    lines.append(f"  parsed_count: {llm_dry_run_result.parsed_count}")
    lines.append(f"  rejected_count: {llm_dry_run_result.rejected_count}")
    lines.append(f"  reviewed_count: {llm_dry_run_result.reviewed_count}")
    lines.append(f"  executable_count: {llm_dry_run_result.executable_count}")
    lines.append(f"  ask_human_count: {llm_dry_run_result.ask_human_count}")
    lines.append(f"  skipped_count: {llm_dry_run_result.skipped_count}")
    lines.append(f"  error: {llm_dry_run_result.error}")

    lines.append("")
    selected = llm_dry_run_result.selected
    if selected is not None and selected.get("selected"):
        action = selected.get("action") or {}
        lines.append("  Selected Preview:")
        lines.append(f"    method: {action.get('method')}")
        lines.append(f"    url: {action.get('url')}")
        lines.append(f"    risk: {action.get('risk')}")
        lines.append(f"    reason: {selected.get('reason')}")
    else:
        lines.append("  Selected Preview: none")

    lines.append("")
    lines.append("  Rejected (up to 5):")
    if llm_dry_run_result.rejected:
        for entry in llm_dry_run_result.rejected[:5]:
            lines.append(f"    - {entry.get('reason')}")
    else:
        lines.append("    (없음)")

    lines.append("")
    lines.append("  Planner Notes:")
    if llm_dry_run_result.planner_notes:
        for key, value in llm_dry_run_result.planner_notes.items():
            lines.append(f"    {key}: {value}")
    else:
        lines.append("    (없음)")

    lines.append("")
    lines.append("  Safety:")
    lines.append("    - dry-run preview only; no proposal was executed.")
    lines.append(
        "    - LLM-selected proposal still requires parser/review/restraint before execution."
    )


def _append_llm_selected_execution(
    lines: list[str], llm_selected_execution_result: dict[str, Any] | None
) -> None:
    """LLM-selected Safe GET Execution 섹션(프로젝트 지정 용어).

    llm_selected_execution_result가 None이면(config의 planner.mode가
    "llm_dry_run"이 아니거나, 아직 계산되지 않았으면) 이 섹션은
    "(계산되지 않음)"으로 표시된다. 이 함수는 실행하지 않는다 — 이미
    PolicyGate이 계산한 결과만 그대로 보여줄 뿐이다.

    "executed"라는 표현은 이 섹션에서만 사용한다 — 위
    "LLM Planner Dry-run Preview" 섹션은 계속 "no proposal was
    executed"로 남아, 두 섹션이 서로 다른 것을 의미함을 명확히
    구분한다.
    """
    lines.append("")
    lines.append("LLM-selected Safe GET Execution:")
    if llm_selected_execution_result is None:
        lines.append("  (계산되지 않음)")
        return

    enabled = llm_selected_execution_result.get("enabled")
    attempted = llm_selected_execution_result.get("attempted")
    executed = llm_selected_execution_result.get("executed")

    lines.append(f"  enabled: {str(enabled).lower()}")
    lines.append(f"  attempted: {str(attempted).lower()}")
    lines.append(f"  executed: {str(executed).lower()}")

    if not executed:
        reason = llm_selected_execution_result.get("reason")
        lines.append(f"  skipped_or_blocked_reason: {reason}")
    else:
        lines.append(f"  method: {llm_selected_execution_result.get('method')}")
        lines.append(f"  url: {llm_selected_execution_result.get('url')}")
        lines.append(f"  risk: {llm_selected_execution_result.get('risk')}")
        lines.append(f"  action_id: {llm_selected_execution_result.get('action_id')}")
        lines.append(
            f"  evidence_event_id: {llm_selected_execution_result.get('evidence_event_id')}"
        )
        status_code = llm_selected_execution_result.get("status_code")
        content_type = llm_selected_execution_result.get("content_type")
        if status_code is not None:
            lines.append(f"  status_code: {status_code}")
        if content_type is not None:
            lines.append(f"  content_type: {content_type}")

    lines.append("")
    lines.append("  Safety:")
    lines.append("    - HTTP requests execute only through ActionBoundary; state-changing methods require operator approval.")
    lines.append(
        "    - Out-of-scope, denied, filtered-failed, and unapproved requests are never executed."
    )


def _append_llm_readonly_loop(
    lines: list[str], llm_readonly_loop_result: dict[str, Any] | None
) -> None:
    """LLM Multi-step Read-only Loop 섹션(프로젝트 지정 용어).

    llm_readonly_loop_result가 None이면(config가 이 모드를 켜지
    않았거나 아직 계산되지 않았으면) "(계산되지 않음)"으로 표시한다.
    이 함수는 실행하지 않는다 — 이미 PolicyGate이 계산한 step별
    결과만 그대로 보여줄 뿐이다.
    """
    lines.append("")
    lines.append("LLM Multi-step Read-only Loop:")
    if llm_readonly_loop_result is None:
        lines.append("  (계산되지 않음)")
        return

    lines.append(f"  enabled: {str(llm_readonly_loop_result.get('enabled')).lower()}")
    lines.append(f"  executed_count: {llm_readonly_loop_result.get('executed_count')}")
    lines.append(f"  blocked_count: {llm_readonly_loop_result.get('blocked_count')}")
    lines.append(f"  finding_count: {llm_readonly_loop_result.get('finding_count')}")
    lines.append(f"  stop_reason: {llm_readonly_loop_result.get('stop_reason')}")

    lines.append("")
    lines.append("  Steps:")
    steps = llm_readonly_loop_result.get("steps") or []
    if not steps:
        lines.append("    (없음)")
    for step_entry in steps:
        lines.append(f"    - step: {step_entry.get('step')}")
        selected = step_entry.get("selected")
        if selected is not None and selected.get("selected"):
            action = selected.get("action") or {}
            lines.append(f"      method: {action.get('method')}")
            lines.append(f"      url: {action.get('url')}")
            lines.append(f"      risk: {action.get('risk')}")
        else:
            lines.append("      selected: none")
        lines.append(f"      executed: {str(step_entry.get('executed')).lower()}")
        lines.append(f"      blocked_reason: {step_entry.get('blocked_reason')}")
        lines.append(f"      action_id: {step_entry.get('action_id')}")
        lines.append(f"      evidence_event_id: {step_entry.get('evidence_event_id')}")
        lines.append(f"      status_code: {step_entry.get('status_code')}")
        lines.append(f"      content_type: {step_entry.get('content_type')}")

    lines.append("")
    lines.append("  Safety:")
    lines.append(
        "    - HTTP requests were eligible only after ScopeGuard, RoE, Response Filter, and approval checks."
    )
    lines.append(
        "    - Denied or unapproved state-changing requests were not executed."
    )


def _append_safety_notes(
    lines: list[str],
    execution_evidence: tuple[dict[str, Any], ...] | None,
    evidence_accounting_complete: bool,
) -> None:
    """Render safety claims from actual wire/effect evidence accounting."""
    lines.append("")
    lines.append("Safety Notes:")
    claims = derive_evidence_safety_claims(
        execution_evidence,
        accounting_complete=evidence_accounting_complete,
    )
    for note in claims.notes():
        lines.append(f"  - {note}")

def render_assessment_report(
    *, operation_id, plan, results, findings, reason, base_report=""
) -> str:
    """Render only pinned scope and committed summaries, never load original evidence."""
    import json

    def display(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    lines = [base_report, ""] if base_report else []
    lines.extend(
        [
            "Final assessment",
            f"Operation: {operation_id}",
            f"Goal: {plan['goal']}",
            f"Constraints: {display(plan['constraints'])}",
            f"Pre-assessment report: {display(plan['report_ref'])} (version {plan['report_version']})",
            f"Approval: {plan['approval_id']}",
            "Approved scope (authorization alone is not a performed check):",
        ]
    )
    for asset in plan["assets"]:
        lines.append(f"  Asset: {asset['kind']} {asset['identifier']}")
    for endpoint in plan["http_reads"]:
        observed = any(
            r.method == endpoint["method"] and r.url == endpoint["url"] for r in results
        )
        lines.append(
            f"  {endpoint['method']} {endpoint['url']}: {'wire recorded' if observed else 'not performed'}"
        )
    verified = [r for r in results if r.artifact is not None]
    verified_refs = [r.ref.to_dict() for r in verified]
    for ref in plan["artifacts"]:
        lines.append(
            f"  Artifact: {display(ref)}: {'verified' if ref in verified_refs else 'not performed'}"
        )
    lines.append(
        "Candidates (pre-assessment inventory only; excluded from performed counts):"
    )
    for entry in plan["candidates"]:
        asset = entry["key"]
        lines.append(f"  {asset['kind']} {asset['identifier']}")
    lines.append(
        f"Performed: {len(verified)} artifact integrity, {len(results) - len(verified)} wire"
    )
    for r in results:
        lines.append(
            f"  Result {r.result_id}: {r.outcome}; evidence={display(r.ref.to_dict())}"
        )
        if r.artifact is not None:
            metadata = r.artifact
            lines.append(
                f"    File integrity only: sha256={metadata.sha256}, bytes={metadata.byte_length}, retained={metadata.retained}"
            )
            lines.append(
                f"    Provenance: collected_at={metadata.collected_at}, imported_at={metadata.imported_at}, envelope={display(metadata.envelope.to_dict())}"
            )
        else:
            lines.append(
                f"    {r.method} {r.url}, action={display(r.action_id)}, persisted HTTP status={r.status_code}, filter={r.filter_status}"
            )
    lines.extend(
        [
            "Wire dispatch is not a security pass. mask_observed denotes a stored redaction marker, not filter attestation.",
            "filter_failed denotes the ROE-RS failure response; its status is not an observed target status.",
            "Findings at close:",
        ]
    )
    for finding in findings:
        lines.append(
            f"  {finding.finding_id}: {finding.status}; result={finding.result_id}"
        )
    lines.append(f"Termination: {reason}")
    return "\n".join(lines) + "\n"
