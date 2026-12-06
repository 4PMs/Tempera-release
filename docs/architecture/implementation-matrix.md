# Implementation matrix

Audit baseline: clean commit `0d43472`; the current repository has since advanced to `874ea8d` in
another session. The attached architecture
PDF supplies the requirements vocabulary. Runtime means reached from the Agent runner;
test means covered by the local suite; external means Docker or a real model was exercised.

## Orchestration and roles

| Requirement | Runtime | Test | Evidence | Remaining gap |
|---|---|---|---|---|
| Objective Ledger | Yes | Yes | `storage/objective_ledger.py`, `TaskStore.show`, `tests/agent/test_adaptive_store.py` | Docker/Console export validation |
| Task Admission | Yes | Yes | `TaskStore.apply_plan` validates IDs, dependencies, cycles, objective and coverage links | External admission/load test |
| Priority calculation | Yes | Yes | `intents/scheduling.py`; `claim_next(...weights=...)` records rationale | Cost/risk calibration experiment |
| Resource Lease | Yes | Yes | `objective_ledger.lease_*`, `TaskStore.claim_next`; lease survives in-flight actions | Docker concurrency proof |
| Dependency scheduling | Yes | Yes | `TaskCoordinator._run_pool`, `TaskStore.claim_next` | External run |
| Stall Detection | Yes | Yes | `orchestration/progress.py`, Coordinator feedback/termination path | Threshold calibration |
| Strategy Agent | Yes | Yes | `agents/strategy`, `AssessmentPlanner`; context includes objectives, gaps, feedback and stall state | Real-model quality |
| Pentest Agent | Yes | Yes | `agents/pentest/agent.py`, bounded `PENTEST_TOOLS`, ActionBoundary dispatcher | Capability breadth |
| Verification Agent | Yes for intent completion | Yes | `agents/verification/agent.py`, runner wiring, follow-up admission, persisted reports | Finding enforcement disabled |
| Correlation IDs | Yes | Yes | run/objective/intent/worker/attempt references on observations | Full Gateway export audit |

## Safety, evidence, and product path

| Requirement | Runtime | Test | Evidence | Remaining gap |
|---|---|---|---|---|
| Scope-aware RoE | Yes | Yes | `scope/`, `runtime/policy_gate.py`, `ActionBoundary` | Real-target proof |
| Impact-aware RoE | Yes | Yes | `runtime/config.py`, `restraint/impact_policy.py`, Safe Proof | Operational PoC |
| Gateway evidence boundary | Yes | Yes | `gateway/`, `apps/gateway/controller/`, Console closure | Independent capture with real model |
| Token/cost budget | Yes | Yes | `agent/run_usage.py`, budget gate, pricing summary | Same-condition KPI experiment |
| Report and Console views | Yes | Yes | Existing orchestration/report endpoints and run-orchestration extension read runtime data | Real-model product E2E |
| Finding verification | Shadow only | Yes | `RuleBasedVerifier`/`HybridVerifier` result in `verification-shadow.json` | `enforced` mode intentionally not enabled |

## Verification and data-consistency rules

Intent completion, finding validity, and actual impact are separate fields. Insufficient
evidence is refused/uncertain/inconclusive feedback; Shadow Verification is advisory and
does not delete, confirm, or promote the stored Finding. Verification feedback is stored in
the TaskStore and restored after restart. Semantic verdicts are cached by evidence basis;
changed evidence gets a new judgement. Gateway post-run verification rejects missing,
cross-run, changed, or uncorrelated evidence.

## Validation actually performed

```text
PYTHONPATH=packages/tempera-agent/src;. pytest -q
484 passed, 8 skipped, 870 subtests passed

current HEAD (`874ea8d`), same command:
502 passed, 8 skipped, 870 subtests passed

pytest -q
37 collection errors: ModuleNotFoundError: No module named 'tempera'

docker compose -f deployment/docker/compose.yaml config --quiet
OK

docker build -f deployment/docker/Dockerfile -t tempera-console:validation-0d43472 .
SUCCESS

manual Compose harness against tempera-console:validation-0d43472
final_status=completed; model_kind=MOCK; workers=2; planner_calls=8; screener_calls=5
```

The Mock E2E exercised Console -> Coordinator -> Workers -> PolicyGate/ActionBoundary ->
Gateway evidence -> Verification/Report. Its scripted `/pages/b` condition was intentionally
unmet, so `goal_met=false` and the termination reason remained `no_executable_intent`.
That is a conservative runtime result, not an infrastructure failure.

## Not yet verified / blockers

1. Approved provider credentials are absent in this environment, so real HybridVerifier and
   real-model Console-to-Report E2E are not run.
2. ARTEX / Tempera 1.0 / Tempera 2.0 same-condition comparison is not run.
3. No performance KPI is invented; rules-only benchmark results remain separate from model results.

Rules-only verification baseline (`python -m tests.benchmark.run_verification`): precision of
verified findings `1.0`, false verified `0`, recall of verifiable findings `1.0`, end-to-end
recall over the synthetic ground truth `0.3`, and inconclusive rate `0.4`. This has zero model
calls and must not be presented as HybridVerifier performance.

Evidence: `tests/artifacts/docker-e2e-validation-0d43472-manual.json`.
