# Phase 1: Goal Management & Objective Runtime

## Outcome

Tempera keeps customer outcome separate from execution.  The existing
`TaskStore` graph remains the single source of truth: Goal nodes own their
legacy operational lifecycle and `objective_ledger` owns coverage, scope,
acceptance conditions, intent links, and evidence links.  No Goal Store,
Objective Manager, or agent role was introduced.

The product-facing `assessment_state` is now exposed on both a Goal and its
Objective without changing the legacy `state` field used by the scheduler.
Supported values are `pending`, `in_progress`, `met`, `partially_met`,
`unmet`, `inconclusive`, and `policy_limited`.  `unmet` is only an explicit
abandonment; a normal assessment that did not establish a conclusion is not
reported as failed merely because it found no vulnerability.

## Reference analysis

- Decepticon's [OPPLAN middleware](https://github.com/BitterSecurity/Decepticon/blob/main/docs/design/opplan-middleware.md),
  [engagement workflow](https://github.com/BitterSecurity/Decepticon/blob/main/docs/engagement-workflow.md), and
  [architecture](https://github.com/BitterSecurity/Decepticon/blob/main/docs/architecture.md)
  informed the use of an explicit objective/acceptance boundary and versioned,
  orchestrator-applied planning. Tempera already has `objective_id`, coverage,
  completion conditions, plan version, and deterministic scheduling, so it
  reuses these rather than adopting OPPLAN middleware.
- ARTEX-KO-Plus's [engine](https://github.com/bdg9412/artex-ko-plus/blob/main/server/engine.go)
  and [main agent](https://github.com/bdg9412/artex-ko-plus/blob/main/agent/mainagent.go)
  informed the distinction between Goal/Intent/Fact/Finding and the
  exploration graph. Tempera retains its SQLite graph and existing three-agent
  roles rather than copying ARTEX's server model.
- `12_1_아키텍처.pdf` was not present in this checkout, so no claim is made
  about its contents. Existing documented architecture and all RoE/Gateway
  boundaries were preserved.

## Runtime audit

| Concern | Classification | Runtime path / result |
| --- | --- | --- |
| Console goal input | Implemented and Runtime-connected | `RunConfig.objectives` → `coverage_config.goal_fields` → `LocalOrchestrator._build_config` → `TaskStore.bootstrap`. |
| Goal, Objective, Intent graph | Implemented and Runtime-connected | `TaskStore` nodes + `objectives` + `intent_contracts`; each intent links by `objective_id`. |
| Acceptance criteria and coverage | Implemented and Runtime-connected | `objective_ledger` stores coverage and conditions; `VerificationAgent` must credit coverage. |
| Intent execution vs customer outcome | Implemented and Runtime-connected | intent `state` remains independent; Goal/Objective now expose `assessment_state`. |
| Explicit goal proof | Implemented and Runtime-connected | Strategy `prove_goal` accepts only an open goal and confirmed Fact/Finding; uncovered required coverage rejects the proof. |
| Observation preservation after refusal | Implemented and Runtime-connected | Coordinator persists valid worker facts when completion verification withholds coverage credit. |
| Finding verification | Partially implemented | Verification produces reports and evidence-backed finding states; it does not turn evidence existence into a goal verdict. |
| Product/benchmark separation | Implemented and Runtime-connected | Runtime does not import benchmark data; console benchmark scoring remains in its separate adapter modules. |
| Console result synthesis | Defective before this change; fixed | Console formerly changed any assessment containing a finding into `goal.success`; this promotion was removed. |
| Actual-model validation | Missing in this environment | Python/pytest launcher is unavailable, and no authorised model credentials/local target were supplied. |

## State and evidence rules

`pending` means no assessment work has affected the Objective. `in_progress`
means an attempt or observation exists but the Objective is not established.
`partially_met` requires at least one independently credited coverage item;
`met` remains an explicit proof (or all required coverage under the existing
no-extra-condition rule). `policy_limited` represents a blocked coverage item.

Facts and Findings are graph nodes, while observations/evidence remain in the
existing evidence and gateway stores. A failed completion verification withholds
coverage credit but does not discard a valid stored observation. RoE blocks are
not credited as coverage or success.

## Changed files

- `packages/tempera-agent/src/tempera/storage/objective_ledger.py`: derived,
  customer-facing assessment states from the existing ledger.
- `packages/tempera-agent/src/tempera/storage/task_store.py`: attaches that
  state to Goal views without a duplicate store.
- `packages/tempera-agent/src/tempera/agent/runner.py`: includes goal-state
  output in native reports.
- `apps/console/backend/runs/orchestration_view.py`: exposes objective state
  while a run is read from SQLite.
- `apps/console/backend/runs/local_orchestrator.py`: removes finding-to-goal
  success synthesis.
- `tests/agent/test_adaptive_store.py`: protects the completed-intent/partial-goal
  distinction.

## Verification status and limits

`git diff --check` passed. The following focused suite passed (24 tests) in an
isolated Python 3.12 environment with the repository's declared dependencies:

```powershell
$env:PYTHONPATH = 'packages/tempera-agent/src'
python -m pytest -q tests/agent/test_adaptive_store.py tests/agent/test_intent_completion.py tests/agent/test_intent_completion_in_a_run.py tests/console/test_console_coverage_config.py tests/runs/test_native_coverage_and_post_run_view.py
```

This is scripted/mock and integration coverage; no real-model validation was
attempted or claimed because no authorised model credentials and isolated target
were supplied. The full repository regression command also completed after
including the Gateway observer's declared dependencies; its result was 35
passed and 3 skipped.

The next phase should persist explicit terminal assessment rationale if product
policy requires a durable distinction between `inconclusive` at run close and
an Objective that is still actively resumable. This phase intentionally avoids
changing RoE, Gateway, action authority, tokenomics, or the UI.
