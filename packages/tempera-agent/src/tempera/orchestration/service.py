"""Small composition root for deterministic orchestration judgements.

The existing Coordinator remains responsible for execution.  This service only
groups pure route decisions and the optional independent-Gateway signal source,
so it neither owns persistence nor changes the Run data contract.
"""
from __future__ import annotations

from tempera.orchestration.decision_engine import DecisionEngine, RouteDecision


class OrchestratorService:
    def __init__(self, *, decision_engine=None, violation_monitor=None):
        self.decision_engine = decision_engine or DecisionEngine()
        self.violation_monitor = violation_monitor

    def decide(self, state: dict, **context) -> RouteDecision:
        return self.decision_engine.decide(state, **context)

    def poll_violation(self):
        if self.violation_monitor is None:
            return None
        return self.violation_monitor.poll()


__all__ = ["OrchestratorService"]
