import unittest

from tempera.orchestration.coordinator import (
    CAPABILITY_ONLY_EMPTY_PLAN_NUDGES,
    MAX_EMPTY_PLAN_NUDGES,
    TaskCoordinator,
)
from tempera.orchestration.progress import (
    CAPABILITY_ONLY_STALL_ROUNDS,
    DEFAULT_STALL_ROUNDS,
    ProgressTracker,
)


class CapabilityOnlyTerminationTests(unittest.TestCase):
    def test_stall_limit_is_unchanged_for_production_and_relaxed_for_capability_only(self):
        self.assertEqual(ProgressTracker().stall_rounds, DEFAULT_STALL_ROUNDS)
        self.assertEqual(ProgressTracker(capability_only=True).stall_rounds,
                         CAPABILITY_ONLY_STALL_ROUNDS)
        self.assertEqual(ProgressTracker(stall_rounds=20, capability_only=True).stall_rounds, 20)

    def test_empty_plan_nudge_limit_is_unchanged_for_production_and_relaxed_for_capability_only(self):
        production = TaskCoordinator(None, None, lambda *args: None)
        capability_only = TaskCoordinator(None, None, lambda *args: None, capability_only=True)
        self.assertEqual(production.max_empty_plan_nudges, MAX_EMPTY_PLAN_NUDGES)
        self.assertEqual(capability_only.max_empty_plan_nudges, CAPABILITY_ONLY_EMPTY_PLAN_NUDGES)


if __name__ == "__main__":
    unittest.main()
