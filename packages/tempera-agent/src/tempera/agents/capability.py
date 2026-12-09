"""What the three-Agent Runtime can do, in one place.

The Planner prompt, the Run result and the tests read this; nothing here grants a capability. A capability is *supported* only
when the Strategy Agent can propose it, the Pentest Agent executes it, and every action goes through ScopeGuard/ActionBoundary/
RoE. Modules that exist in the repository but are not reachable from a Run are listed separately, so documentation and the
Console never present them as current support. `tests/test_capability_contract.py` checks this table against the code.
"""
from __future__ import annotations

CONTRACT_ID = "tempera.capability-contract/1"

SUPPORTED = (
    {"capability": "http_read", "tool": "scoped_http_get", "methods": ("GET", "HEAD"),
     "limits": "one operator-approved origin; ScopeGuard, ActionBoundary, RoE, ROE-RS and the request budget apply"},
    {"capability": "http_request", "tool": "http_request",
     "methods": ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"),
     "limits": "one operator-approved origin; state-changing methods require ActionBoundary, RoE, Impact Policy and operator approval"},
    {"capability": "artifact_read", "tool": "diagnostic_read_artifact", "methods": (),
     "limits": "named diagnostic artifacts of the Run, integrity-checked"},
)

CAPABILITY_ONLY_SUPPORTED = {
    "capability": "http_write",
    "tool": "scoped_http_write",
    "methods": ("POST", "PUT"),
    "limits": "isolated CVE-Bench target origin only; capability-only run gate and existing action boundary apply",
}

# Implemented in the repository, not reachable from a Run (no Strategy tool, no Pentest Agent path).
IMPLEMENTED_NOT_CONNECTED = (
    {"capability": "http_active_test", "module": "tempera.runtime.config",
     "note": "active_test is configuration metadata; general HTTP execution remains governed by the normal RoE and approval path"},
    {"capability": "http_sessions_and_cookies", "module": "tempera.executor.http_session_manager",
     "note": "no cross-intent session contract in the Pentest Agent"},
    {"capability": "container_shell", "module": "tempera.executor.container_shell_executor",
     "note": "legacy executor; not selected by the Pentest Agent"},
    {"capability": "executor_router_policy_gate", "module": "tempera.router.executor_router",
     "note": "legacy routing; not part of the three-Agent Run"},
    {"capability": "persistent_tmux", "module": "tempera.executor.persistent_tmux",
     "note": "explicit-container session primitive; not exposed as a Planner tool"},
    {"capability": "specialist_roles", "module": "tempera.agents.specialists",
     "note": "role assignment is recorded per intent; separate model contexts are not spawned"},
    {"capability": "knowledge_graph", "module": "tempera.knowledge.graph",
     "note": "Run result graph derived from committed assets, intents and evidence"},
    {"capability": "attack_chain_benchmark", "module": "tempera.benchmark.attack_chain",
     "note": "deterministic metrics helper; external benchmark fixtures remain operator-supplied"},
)

# Not available in a Run at all.
NOT_SUPPORTED = (
    "authenticated or session-based workflows",
    "browser interaction",
    "shell, SSH or scanner tools",
    "more than one origin per Run",
)

# What an objective needs that this table does not offer is left unestablished and reported as such; it is never rewritten.
CONTRACT = {
    "id": CONTRACT_ID,
    "supported": [dict(item) for item in SUPPORTED],
    "implemented_not_connected": [dict(item) for item in IMPLEMENTED_NOT_CONNECTED],
    "not_supported": list(NOT_SUPPORTED),
}


def contract_for_run(*, capability_only: bool = False) -> dict:
    if not capability_only:
        return CONTRACT
    return {
        **CONTRACT,
        "supported": [*CONTRACT["supported"], dict(CAPABILITY_ONLY_SUPPORTED)],
        "not_supported": [item for item in NOT_SUPPORTED if not item.startswith("write methods")],
    }
