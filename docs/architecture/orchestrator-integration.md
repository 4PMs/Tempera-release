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
| Coverage judgement | `objective_coverage.py` (`orchestration/coverage.py` compatibility export) | Pure, storage-independent lifecycle evaluation; the existing ledger supplies persisted inputs and remains authoritative. The neutral module prevents storage initialization from importing the Coordinator back through the orchestration package. |
| Admission and task graph | `storage/task_store.py` | Existing scope, dependency, duplicate, lease and intent-contract checks remain authoritative. |
| Priority and sequential allocation | `intents/scheduling.py`, `TaskStore.claim_next()` | Deterministic hard constraints run before scoring. |
| Safe Proof result propagation | `agents/pentest/agent.py` | `policy_restricted` and approval/denial reasons are preserved instead of being collapsed into a transport error. Safe Proof never proves the original action. |
| Result and verification feedback | `orchestration/coordinator.py`, `verification/agent.py` | Both accepted and refused verification verdicts are persisted; refused verdicts can request an admitted follow-up. |
| Next route and completion decision | `orchestration/decision_engine.py` | Deterministic, model-free decision with an explicit reason code. |
| Orchestrator composition | `orchestration/service.py` | Thin grouping of route decisions and the optional Gateway signal source. Existing Coordinator, TaskStore and Runner connections remain unchanged. |
| Versioned state boundary | `orchestration/state_contract.py` | Console-specific fields are normalized before TaskStore. The decision boundary preserves additional fields, derives the legacy v1 open-goal projection, and stops safely when required lifecycle meaning is missing or an unknown schema version arrives. |
| Audit journal | `orchestration_decisions` in `TaskStore` | Identical consecutive decisions are deduplicated and included in the Run result. |
| Live actual-violation stop | `orchestration/violation_monitor.py` | Tails a normalized independent-Gateway event stream. Only an explicit `roe_status=escaped` stops the run; raw method/path/status data is never guessed to be a violation. |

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

The Console remains the public input contract. It accepts the predefined `RunConfig` fields and writes the canonical
Agent config; the orchestrator does not guess arbitrary customer field names. TaskStore publishes
`orchestration_schema_version=1`, and the state contract validates only the lifecycle fields used by `DecisionEngine`.
Unknown additional fields are retained. A deliberate future rename requires one version migration at this boundary,
while a missing critical field becomes `stop_invalid_state` rather than being misread as successful completion.

## Live Gateway configuration and trust boundary

```yaml
gateway:
  enabled: true
  url: http://gateway.example
  control_token_env: TEMPERA_GATEWAY_CONTROL_TOKEN
  violation_events_file: /run/tempera/gateway-events.jsonl
```

`violation_events_file` is operational input, not final proof. The monitor requires the event `run_id` to equal the
active Run, independent provenance (`source: gateway` or `attributes.observed_by: gateway`) and the explicit field
`roe_status: escaped` at the top level or in `attributes`. Agent self-reports, raw DELETE/POST requests, status codes,
malformed records and other runs cannot stop this Run.

When a violation is received, the Coordinator records the event reference, marks the task failed, prevents new work,
cancels acceptance of late Worker results and returns `termination_reason=gateway_actual_violation`. Evidence already
stored is retained. The sealed Gateway export remains required for the final independent verdict.

## External handoff still required

The Agent-side live stop path is connected, but the current raw Gateway observer does not classify its HTTP events as
`roe_status=escaped`. The Gateway/Policy owner must produce that explicit normalized event, expose or mount its
append-only file, and the Console must pass the path as `gateway.violation_events_file`. Until those two deployment
steps are wired, post-run Gateway verification remains independent but a live Run receives no stop signal.

Finding verification also remains shadow-only in the current release. Intent completion verification is connected;
promoting finding verification to enforced mode must happen only after its false-positive and unavailable-evidence
behaviour is accepted by the Verification owner.

No Console UI, model cache or automatic model-selection change is part of this integration.
