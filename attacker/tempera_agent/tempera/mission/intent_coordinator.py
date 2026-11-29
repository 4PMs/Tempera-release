"""Compatibility adapter for explicitly declared, offline mission jobs."""

from __future__ import annotations

from tempera.assessment.jobs import Intent as Intent  # public compatibility export
from tempera.runtime.policy_gate import PolicyGate


class IntentCoordinator(PolicyGate):
    """Use the same lifecycle as a general run; never assign a worker or planner."""

    def __init__(self, config, **options):
        super().__init__(config, mission=True, **options)

    @property
    def core(self):
        return self
