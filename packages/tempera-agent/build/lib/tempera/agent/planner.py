"""Compatibility alias: the Strategy Agent moved to tempera.agents.strategy.planner.

The old module name resolves to the same module object, so imports and monkeypatching behave as before.
"""
import sys

from tempera.agents.strategy import planner as _planner

sys.modules[__name__] = _planner
