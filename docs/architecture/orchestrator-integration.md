# Coverage-driven orchestrator integration

## Purpose

The orchestrator owns assessment lifecycle decisions. It does not execute target actions and it does not let a
model decide whether a lifecycle transition is allowed. The Strategy Agent may propose tasks; the Pentest Agent may
execute only admitted tasks through the existing ActionBoundary; the Verification Agent judges stored evidence.

The design borrows the separation between OPPLAN ownership, orchestration and specialist execution described by
[BitterSecurity/Decepticon](https://github.com/BitterSecurity/Decepticon), but does not copy its agent graph or code.
Tempera adds customer-objective coverage, Impact-aware RoE, Safe Proof, an independent Gateway and persisted decision
reasons.

## Runtime flow

```mermaid
flowchart TD
    A[Customer contract<br/>asset, objective, impact scopes and budgets] --> B[ObjectiveLedger<br/>coverage and completion criteria]
    B --> C[Task admission<br/>scope, relevance, dependencies, duplicates and budget]
    C --> D[Deterministic scheduler<br/>coverage gain, risk, cost and priority]
    D --> E[Strategy / Pentest / Verification route]
    E --> F[PolicyGate and ActionBoundary]
    F --> G[Executor]
    G --> H[Evidence and independent verification]
    H --> I[Coverage lifecycle update]
    I --> J[DecisionEngine<br/>continue, replan, verify, approve, stop or complete]
    J --> B
```

## Implemented contracts

| Architecture responsibility | Runtime implementation | Notes |
|---|---|---|
| Customer objective and coverage ledger | `storage/objective_ledger.py` | Coverage exposes `uncovered`, `planned`, `in_progress`, `covered`, `verified`, `restricted`, and `inconclusive` lifecycle states. The existing `open/covered` database field remains the compatibility source of truth. |
| Admission and task graph | `storage/task_store.py` | Existing scope, dependency, duplicate, lease and intent-contract checks remain authoritative. |
| Priority and sequential allocation | `intents/scheduling.py`, `TaskStore.claim_next()` | Deterministic hard constraints run before scoring. |
| Safe Proof result propagation | `agents/pentest/agent.py` | `policy_restricted` and approval/denial reasons are preserved instead of being collapsed into a transport error. Safe Proof never proves the original action. |
| Result and verification feedback | `orchestration/coordinator.py`, `verification/agent.py` | Both accepted and refused verification verdicts are persisted; refused verdicts can request an admitted follow-up. |
| Next route and completion decision | `orchestration/decision_engine.py` | Deterministic, model-free decision with an explicit reason code. |
| Audit journal | `orchestration_decisions` in `TaskStore` | Identical consecutive decisions are deduplicated and included in the Run result. |

## Decision precedence

1. An independently observed actual policy violation stops subsequent work.
2. An exhausted run budget stops new model-backed work.
3. Required approval pauses work.
4. Running work is allowed to settle; admitted work is dispatched.
5. Complete coverage with pending conditions is sent to verification.
6. Verification refusal, policy-restricted coverage, inconclusive evidence or a stall requests re-planning.
7. The run completes only when the customer objective completion state is satisfied, not merely when an intent ends.

Clear state is handled by code. The model is used only when a new strategy or a semantic judgement is genuinely
required.

## External handoff still required

The current Gateway contract produces trustworthy independent evidence after a session is sealed. It does not yet
stream a classified `actual_policy_violation` event into `TaskCoordinator` during the run. `DecisionEngine` defines
the stop route, but the Gateway/Console owner must supply the live event source and call the coordinator stop path.
Until that is wired, post-run Gateway verification remains independent but cannot terminate already-running work.

Finding verification also remains shadow-only in the current release. Intent completion verification is connected;
promoting finding verification to enforced mode must happen only after its false-positive and unavailable-evidence
behaviour is accepted by the Verification owner.

No Console UI, model cache or automatic model-selection change is part of this integration.
