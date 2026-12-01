"""The three specialised Agent roles and the deterministic Orchestrator that connects them.

Strategy   decides what to examine next. Reads the task graph, the objective ledger and filtered
           observations; writes only intents, goal proofs and finding proposals. Cannot touch the target.
Pentest    carries out one assigned intent. Reads the intent contract and a bounded, isolated context;
           reaches the target only through ActionBoundary and the tools its capability list allows.
           Cannot add intents, prove goals or report findings.
Verification judges, from a context separate from the Worker, whether the stored evidence meets an
           intent's contract (and, in shadow mode, whether a finding is supported). Has no execution
           permission: anything it wants examined again is a request that the Orchestrator admits like
           any other intent, and ActionBoundary then authorises.

All three may use the same model; they differ in role, inputs, outputs, context and authority. Their
model calls are metered under separate usage labels and share the one run token budget.
"""
from __future__ import annotations

# Usage-log agent label -> role. Labels not listed are guard components, not Agent roles.
ROLE_BY_USAGE_LABEL: dict[str, str] = {
    "planner": "strategy",
    "strategy": "strategy",
    "worker_constraints": "pentest",
    "pentest": "pentest",
    "verification": "verification",
}
