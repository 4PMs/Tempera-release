# Tempera architecture

This is a current-state implementation audit. The attached architecture PDF is the
requirements baseline. A feature is runtime-connected only when the current run path
reaches it; tests and class existence are recorded separately.

## Validation snapshot

- Requested validation baseline: `0d43472`; current repository HEAD is `874ea8d` with later Console objective/coverage and usage changes from another session.
- Working tree: not clean; other-team changes were not modified.
- Test command: `PYTHONPATH=packages/tempera-agent/src;. pytest -q`.
- Pinned baseline result: `484 passed, 8 skipped, 870 subtests passed`.
- Current HEAD (`874ea8d`) result: `502 passed, 8 skipped, 870 subtests passed`.
- Compose configuration: valid; pinned clean image built and manually started with Compose.
- Docker build and Mock Compose E2E: verified against `0d43472`.
- Real-model E2E: blocked because approved provider credentials are absent.

## Current runtime structure

| Process | Source | Runtime responsibility |
|---|---|---|
| Console | `apps/console/backend` | Run lifecycle, RoE/approval, persistence, orchestration views, reports |
| Agent | `packages/tempera-agent/src/tempera` | Strategy/Planner, Coordinator, Pentest Worker, Verification, ActionBoundary |
| Gateway | `apps/gateway/observer` | Observation and evidence sealing |
| Gateway Controller | `apps/gateway/controller/` | Independent session/evidence store |

The run path is Console -> Agent runner -> TaskStore/TaskCoordinator -> PentestAgent ->
ActionBoundary/PolicyGate -> Gateway/evidence -> VerificationAgent and Shadow finding
verifier -> persisted report.

## Requirement status

| Area | Current status | Runtime evidence | Remaining gap |
|---|---|---|---|
| Capability / methodology | Partial | Methodology context and bounded PentestAgent are wired | Real-target capability measurement |
| Orchestration | Connected | Objective ledger, admission, computed scheduling, leases and stall handling are in runner path | Calibration experiment |
| Tokenomics | Partial | Usage log, budget gate and pricing summary are connected | Model selection/caching/context KPI |
| Scope / Impact RoE | Connected | Scope checks, ActionBoundary and Safe Proof are exercised | Operational PoC |
| Agent role separation | Connected | Strategy, Pentest and Verification have separate contracts and permissions | Real-model quality |
| Verification | Intent completion connected; Finding verification Shadow | Feedback persists/restores; Shadow result and limits/requests are exposed | Enforced mode and real HybridVerifier |
| Product integration | Mock E2E connected | Console and Gateway Controller run in Compose; existing views read runtime data | Real-model Console-to-Report E2E |

## Safety limits

- `verification.mode=enforced` remains intentionally disabled.
- Shadow verification never silently deletes, confirms, or promotes a Finding.
- Intent completion, Finding validity, and actual impact are separate results.
- No ARTEX or version-comparison KPI is reported without same-condition execution.

The pinned image `tempera-console:validation-0d43472` passed the isolated Mock E2E.
The scripted `/pages/b` condition was intentionally unmet, so the run reported
`goal_met=false` and `no_executable_intent`; this is a conservative product result.

See [docs/architecture/implementation-matrix.md](docs/architecture/implementation-matrix.md)
for evidence and blockers.
