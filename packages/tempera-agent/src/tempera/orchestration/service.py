"""Small composition root for deterministic orchestration judgements.

The existing Coordinator remains responsible for execution.  This service only
groups pure route decisions and the optional independent-Gateway signal source,
so it neither owns persistence nor changes the Run data contract.
"""
from __future__ import annotations

from tempera.orchestration.decision_engine import DecisionEngine, RouteDecision
from tempera.orchestration.state_contract import OrchestratorStateContract, OrchestratorStateError


class OrchestratorService:
    def __init__(self, *, decision_engine=None, violation_monitor=None, state_contract=None):
        self.decision_engine = decision_engine or DecisionEngine()
        self.violation_monitor = violation_monitor
        self.state_contract = state_contract or OrchestratorStateContract()

    def decide(self, state: dict, **context) -> RouteDecision:
        # Independent safety stops do not depend on the rest of the TaskStore
        # projection and retain their precedence even when that state is bad.
        if context.get("actual_policy_violation") or context.get("budget_exhausted"):
            return self.decision_engine.decide(state if isinstance(state, dict) else {}, **context)
        try:
            normalized = self.state_contract.normalize(state)
        except OrchestratorStateError as exc:
            return RouteDecision("stop_invalid_state", "orchestrator_state_invalid", {
                "schema_version": (state.get("orchestration_schema_version")
                                   if isinstance(state, dict) else None),
                "errors": list(exc.errors),
            })
        return self.decision_engine.decide(normalized, **context)

    def poll_violation(self):
        if self.violation_monitor is None:
            return None
        return self.violation_monitor.poll()


__all__ = ["OrchestratorService"]
