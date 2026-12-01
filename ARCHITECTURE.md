# Tempera architecture

This document separates **what the code does today** from **the target structure**. Evidence for every
claim is in [docs/architecture/implementation-matrix.md](docs/architecture/implementation-matrix.md);
paths are in [component-map.md](docs/architecture/component-map.md); the run path is in
[execution-flow.md](docs/architecture/execution-flow.md).

## Current structure (as implemented)

| Process | Source | Responsibility |
|---|---|---|
| Console | `apps/console/backend` (+ built UI in `apps/console/frontend`, `apps/console/web`) | Run lifecycle, RoE/approval, persistence, reports. Launches the Agent locally and reads its results |
| Agent | `packages/tempera-agent/src/tempera` | Planner (LLM), deterministic coordinator, ActionBoundary, evidence, verification |
| Gateway | `gateway/` | Observer, evidence sealing |
| Gateway Controller | `apps/gateway/controller/` | Independent session and evidence store. Console only reads sealed evidence |

All four ship in one Docker image (`deployment/docker/Dockerfile`) and run as two Compose services
(console, gateway-controller). Execution and evidence authority stay split between the Agent and the Controller.

### Orchestrator in one paragraph

An LLM Planner proposes intents with contracts (dependencies, completion conditions, required evidence).
A deterministic `TaskCoordinator` validates and stores them, claims the highest-priority intent whose
dependencies are done into up to N parallel Worker slots, runs actions through `ActionBoundary`, and
refuses to accept "done" unless `judge_completion` finds matching stored observations. The Planner is
called again when results arrive. The run ends when no goal is open or a limit or stop applies.

### Gaps against the intended design

The design called for a coverage ledger keyed by objective, goal/cost/risk-aware scheduling, shared-resource
conflict control, progress-based stall detection, and an independent Verification Agent. Today:

- No `objective_id`; goals are flat. Priority is written by the Planner LLM.
- `resource_constraints` is stored but never enforced.
- No progress-based stall detection; no verification-driven extra-evidence request.
- Finding verification is shadow only; `verification.mode=enforced` refuses to start.
- Docker image build and real-model behaviour were not re-verified in this audit.

## Target structure (not yet built)

```
apps/{console,gateway,gateway-controller}/   executables, thin
packages/tempera-agent/src/tempera/
    agents/ orchestration/ intents/ roe/ execution/ verification/
    evidence/ tokenomics/ methodology/ providers/ storage/ runtime/
deployment/  docs/  scripts/  tests/  benchmarks/
```

Already matching: `orchestration`, `intents`, `storage`, `verification`, `evidence`. Not yet created
because nothing would live in them: `agents`, `roe`, `execution`, `tokenomics`, `methodology`, `providers`
(their code sits in `agent/`, `scope/`, `roe_rs/`, `tools/`, `executor/`, `router/`). The migration order and
compatibility rules are in [docs/repository-structure-migration.md](docs/repository-structure-migration.md).

Blockers before moving more: `tempera.db.tasks` has 20+ importers; Console imports are `console.*` and
Compose runs `gateway_controller.tempera_gateway_controller.main`; Console files are under concurrent edit.
