# Live Run: what the Runtime records, what the Console shows, what is missing

Written after connecting the Live Run page to the records the Agent already stores (commits after `6cffcb7`). It separates three cases:
**recorded and now shown**, **recorded but only at the end of the Run**, and **not recorded at all**. Nothing in the Console invents an
event for the third case.

## Recorded and now shown

| Record (written by) | Console API | Shown as |
|---|---|---|
| `WorkerObservation.boundary_status / policy_ref / policy_reason / action_id` (`agent/runner.py`, in `worker-results.json`) | `GET /api/runs/{id}/policy-trace`, and `observations[]` of `/orchestration` (these keys were dropped before) | Scope block, Impact block, other policy denial, duplicate, not executable, awaiting approval |
| `WorkerObservation.safe_proof` (`tools/worker_dispatch.py::_safe_proof`) | `policy-trace` → `items[].safe_proof` | Safe Proof steps; only steps that were recorded |
| `intercept_pending` (task database, live) | `policy-trace` | Awaiting approval, decided by a person (`human_only`) |
| `operator_instructions` refused as `outside_scope` (task database, live) | `policy-trace` | "범위 이탈 제안(운영자 지시)" |
| `usage.budget_state` (`agent/run_usage.py::budget_state`, in `worker-results.json`) | `/orchestration` → `model_usage.budget_state` | Budget, consumed, reserved, available, exhausted |
| `verification-gateway.json` correlation | `policy-trace.limits.independent_observation`, `/finding-verification.post_run` | Declared / observed / matched / observed-but-not-declared counts |

## Recorded, but only when the Run ends

`worker-results.json` is written at the end. So a refused action (Scope, Impact, other denial), a duplicate, the Safe Proof record,
`usage.budget_state` and `progress.events` (replan, stalled) are **not available while the Run is going**. During a Run the Console has only
`intercept_pending` and `operator_instructions`. The Live page says so instead of showing zero.

## Not recorded by the Runtime

1. **A decision event at the moment of the decision.** The ActionBoundary returns an `ActionOutcome` and the dispatcher turns it into a
   `WorkerToolResult`, but nothing is appended to a stream when a request is refused. Minimal contract that would close this (to be added by
   the Agent owners; the Console already has the reader for the stored form):

   ```json
   {"event": "policy_decision", "timestamp": "...", "run_id": "...", "intent_id": "intent-1-1-1", "action_id": "action-...",
    "action": {"method": "DELETE", "target": "http://.../app/records/1"},
    "boundary_status": "denied | approval_required | duplicate | task_unavailable | filtered",
    "policy_ref": "asset_scope | impact_aware_roe | human_only_approval | ...", "policy_reason": "...",
    "impact_categories": ["data_integrity"], "executed": false}
   ```
2. **Task Admission.** There is no Task Admission record separate from the ActionBoundary's; admission refusals are not distinguishable from
   boundary refusals in the stored data.
3. **A scope violation that was executed.** Only independent observation could show it. The Gateway correlation counts declared and observed
   actions (`unexpected_observed_count`) but does not say whether an unexpected action was inside the approved scope. The Console shows
   "not measured" for executed scope deviations, never 0.
4. **The reserved size of a refused model call.** `reserve_request` raises `TokenBudgetExceeded` when `remaining - input_estimate < 1`
   (`input_estimate` is the request's JSON length), but the estimate is not stored. A Run can therefore end on its budget with
   `used < configured` (observed: 5,498 of 12,000). The Console states the rule and that the reserved amount is not recorded.
5. **"Post-run verification pending".** `status.json` has no such state; `verification-gateway.json` appears after the step. The Console can
   say the record exists or does not, not that it is pending.
6. **Per-role usage while the Run goes.** Written at the end; shown after.

## Technical debt (do not fix by patching the bundle)

- **Frontend source.** The deployed bundle is not built from the source left in git history (`57e4412^`): the entry `index-empty-v27.js` and
  the hash-named chunks differ, and ~30 `extensions/*.js` patch the DOM. Recover or rebuild the source before large UI work.
- **Time limit 120.** The form defaults to 120 and the "표준" preset sends 120; the backend reads 120 as "not set" and the Run gets 900
  (`local_orchestrator.py`, `max_run_seconds`). A typed 120 cannot be told from the default. The presets are 빠름 60 / 표준 900 / 심층 600,
  so 심층 is shorter than 표준. The form now shows 900 and says so. Fix needs the form and the backend together.
- **Run creation paths without the contract review.** The review covers `/api/runs/batch` and `/api/runs/draft` from `/start`. The form's
  "예약" button has no server path in the bundle (no `/api/runs/schedule`); a draft made from another page is not reviewed. Server-side
  validation is the same for both endpoints (`_prepare_run_payload`, `_build_config`).

## Phase 3-5 Agent–Console handoff

| Contract item | Current source | Missing field/state | Needed time | Console surface |
|---|---|---|---|---|
| Task Admission | ActionBoundary/worker result | Durable admission event separate from boundary refusal | During admission | Live Run, Report limitations |
| Live Policy Decision | End-of-run `worker-results.json` | Streamed decision event with `executed` flag | At decision | Live Run, RoE/Safe Proof |
| Executed Scope Violation | Gateway correlation | Independent inside/outside approved-scope verdict | After observation | Overview, Report |
| Safe Proof final result | `policy-trace.items[].safe_proof` | Final claim-level outcome and limitations | After proof and verification | Findings, Report |
| Token Reservation | `usage.budget_state` | Per-request reserved/refused amount while running | At reservation | Live Run, Overview |
| Post-run verification | `verification-gateway.json` | Explicit pending/completed/failed state | Between Run end and verification | Live Run, Report |
| Retest Finding identity | Console `remediations.original_finding_id`, `retests.retest_finding_id` | Agent must preserve finding identity when producing a retest result | Retest creation/result | Retest, Findings, Report |
