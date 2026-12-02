"""Deterministic next-route decisions for the assessment orchestrator.

This module does not execute work and does not call a model.  It converts the
persisted task, objective and intent state into one explicit route so that the
Coordinator's reason for continuing, re-planning, verifying or stopping is
auditable.  A model may still propose a plan, but it cannot choose a lifecycle
transition that contradicts these rules.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RouteDecision:
    route: str
    reason_code: str
    detail: dict = field(default_factory=dict)


class DecisionEngine:
    """Choose the next orchestration route from stored, observable state."""

    def decide(self, state: dict, *, budget_exhausted: bool = False,
               approval_pending: bool = False, actual_policy_violation=False,
               stalled: bool = False) -> RouteDecision:
        if actual_policy_violation:
            detail = (dict(actual_policy_violation)
                      if isinstance(actual_policy_violation, dict) else {})
            return RouteDecision("stop_policy_violation", "gateway_actual_violation", detail)
        if budget_exhausted:
            return RouteDecision("stop_budget", "run_budget_exhausted")
        if approval_pending or state.get("status") == "paused":
            return RouteDecision("wait_approval", "operator_or_policy_approval_required")

        status = state.get("status")
        if status in ("done", "failed", "timeout"):
            return RouteDecision("complete" if status == "done" else "inconclusive",
                                 f"task_{status}")
        if not state.get("bootstrapped") or state.get("queued"):
            return RouteDecision("wait", "task_not_ready")

        objectives = tuple(state.get("objectives") or ())
        open_goal_ids = tuple(state.get("open_goal_ids") or ())
        if not open_goal_ids:
            if any(item.get("status") == "met" for item in objectives):
                return RouteDecision("complete", "all_customer_objectives_met")
            return RouteDecision("complete", "no_open_customer_objectives")

        intents = tuple(state.get("intents") or ())
        running = [item for item in intents if item.get("state") == "running"]
        open_intents = [item for item in intents if item.get("state") == "open"]
        if running:
            return RouteDecision("await_result", "assigned_work_in_progress", {
                "intent_ids": [item.get("intent_id", item.get("id")) for item in running],
            })
        if stalled:
            return RouteDecision("request_replan", "progress_stalled")
        if open_intents:
            return RouteDecision("dispatch_next_task", "admitted_work_available", {
                "intent_ids": [item.get("intent_id", item.get("id")) for item in open_intents],
            })

        covered = [item.get("objective_id") for item in objectives if item.get("status") == "covered"]
        if covered:
            return RouteDecision("request_verification", "coverage_complete_conditions_pending", {
                "objective_ids": covered,
            })

        lifecycle = {
            coverage.get("lifecycle_state")
            for objective in objectives for coverage in objective.get("coverage", ())
        }
        if state.get("verification_feedback"):
            return RouteDecision("request_replan", "verification_refused_or_uncertain")
        if "restricted" in lifecycle:
            return RouteDecision("request_replan", "coverage_restricted_by_policy")
        if "inconclusive" in lifecycle:
            return RouteDecision("request_replan", "coverage_attempt_inconclusive")
        gaps = [
            {"objective_id": item.get("objective_id"), "gaps": item.get("gaps", [])}
            for item in objectives if item.get("gaps")
        ]
        if gaps:
            return RouteDecision("request_replan", "uncovered_customer_objective", {"objectives": gaps})
        return RouteDecision("inconclusive", "no_deterministic_route")


__all__ = ["DecisionEngine", "RouteDecision"]
