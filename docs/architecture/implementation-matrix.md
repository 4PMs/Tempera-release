# Implementation matrix

Audit of the Tempera orchestrator design against the code at `98e93ef` (working tree
with one other session's uncommitted edit to `apps/console/backend/runs/local_orchestrator.py`).

Judgement rule: a class or file existing is not "implemented". A row is **구현 완료** only when
the code is called on the real run path and a test exercises it. Paths below are relative to
`packages/tempera-agent/src/tempera/` unless they start with `console/`.

Evidence legend: **code** = exists; **call** = reached from `agent/runner.py` or Console on a real run;
**mock** = a test with fake provider/transport; **docker** / **model** = verified against a built image /
a real LLM. **This audit ran only the unit/integration suite (401 passed, 8 skipped). It did not build
Docker images or call a real model, so `docker` and `model` are "not verified here" for every row.**

## 1. The five orchestrator stages

| # | Design item | Verdict | Where (file : symbol) | Called by → calls | Input → output | State | Tests | In a real run? |
|---|---|---|---|---|---|---|---|---|
| 1 | Goal coverage ledger and approval-condition link | **부분 구현** | `storage/task_store.py` : `bootstrap`, `mark_goal_met`, `_goals_proved`; goals are `nodes(kind='goal')` | `agent/runner.py` → `TaskStore.bootstrap`; Planner returns `proofs=(goal_id, evidence_id)` → `apply_plan` | goal strings → open/met goals with the proving evidence id | SQLite `nodes`/`edges` in the run's task DB | `test_intent_orchestration`, `test_planner_intent_contracts` | Yes. **No `objective_id` exists in the Agent code**, and there is no per-objective ledger of what coverage is still missing. A goal is a text row that is open or met. The approval conditions live in `apps/console/backend/roe/*`, not in the ledger. |
| 2 | Task Admission / registrability check | **부분 구현** | `storage/task_store.py` : `_contract_payload`, `apply_plan`, `add_intent`; `intents/tracker.py` : `IntentTracker`; `agent/planner.py` : lines ~784-800 | Coordinator `apply_plan` → rejects with `ValueError` | planner intent request → stored node or rejection | `intent_contracts` table | `test_planner_intent_contracts`, `test_intent_orchestration` | Yes. Checks: shape, duplicate `intent_id`, unknown dependency, cycle, scope (out-of-scope action is a task failure). `TaskStore.admit` is **task-level** queue admission at bootstrap, not intent admission. No cost, risk or "is this already covered" check at admission. |
| 3 | Dependency-based automatic parallel scheduler | **부분 구현** | `orchestration/coordinator.py` : `TaskCoordinator._run_pool`; `storage/task_store.py` : `claim_next` | `agent/runner.py` → `TaskCoordinator.run(worker_count=N)` | open intents → claimed intent per slot | `nodes.state/owner/priority`, `edges(depends_on)` | `test_parallel_and_termination`, `test_intent_orchestration` | Yes. `claim_next` orders by `priority DESC, id ASC`, skips intents whose `depends_on` is not done, and each slot claims atomically. **Priority is an integer the Planner LLM writes**; code does not compute it from goals, evidence, cost or risk. **`resource_constraints` is stored and shown but never enforced**, so two intents on the same shared resource can run together. |
| 4 | Result and independent verification applied | **구현 완료** (intent) / **부분 구현** (finding) | `intents/completion.py` : `judge_completion`; `orchestration/coordinator.py` : `settle`; `agent/runner.py` : `completion_verified` | Coordinator `settle` → verifier → `apply_worker_result(state='blocked', reason=…)` | worker result + stored observations → complete / refused with reason | `status_reason`, observation records | `test_intent_completion`, `test_intent_completion_in_a_run` | Intent completion: a Worker's "done" is demoted to `blocked` unless stored observations meet the intent's contract; the refusal reason reaches the next planning round. Finding verification: only `RuleBasedVerifier` in **shadow** mode is wired. `verification.mode=enforced` raises `requires the VerificationAgent to be connected`. |
| 5 | Next path and goal-based completion | **부분 구현** | `orchestration/coordinator.py` : `_run_pool`, `_settle_timeout`; `agent/planner.py` : `_context` | same | task state → next Planner call or terminal status | `status`, `termination_reason` | `test_termination_in_a_run`, `test_parallel_and_termination` | Planner is re-called when a Worker result arrives (`worker_revision > planner_revision`), on a heartbeat, and for a final judgement at the deadline. Terminal `done` when no goal is open. `_context` shows each intent's contract id, dependencies, conditions and status reason, so re-planning can see why one was refused. **No progress-based stall detector**: `stalled` is returned only when a Planner call failed with no new observation. |

## 2. Adaptive orchestration detail (Phase 4)

| Item | Verdict | Finding |
|---|---|---|
| Per-objective coverage ledger | 미구현 | No `objective_id`; goals are flat rows (see 1). |
| Intent execution contract | 구현 완료 | `intent_contracts`: `depends_on`, `asset_scope`, `methodology_id`, `completion_conditions`, `required_evidence`, `roe_snapshot`, `resource_constraints`, `plan_version`. |
| Plan version | 부분 구현 | `plan_version` is a free string on each intent (default `"1"`). Nothing compares versions, supersedes an old plan or links a re-plan to a version. |
| Dependency graph | 구현 완료 | `edges(depends_on)`, cycle check, `claim_next` gating, `dependency_failed` / `dependency_not_completed` reasons. |
| Goal-based priority calculation | 미구현 | Priority is LLM-supplied. Not influenced by code from customer goals or evidence. |
| Cost / risk based task selection | 미구현 | No selection by cost or risk. Risk is attached to a single action (`WorkerToolDispatcher.dispatch(risk=…)`) and enforced by ActionBoundary, not by the scheduler. |
| Parallel Worker assignment | 구현 완료 | `worker_count` slots (`owner#N`). Count of Worker *instances* is a runtime setting. |
| Duplicate-work prevention | 부분 구현 | Action level: `reserve_action` / `has_action_attempt` with an `action_key`. Intent level: duplicate `intent_id` only; "do not repeat an active direction" is a prompt instruction, not code. |
| Shared-resource conflict prevention | 미연동 | `resource_constraints` stored, never read by `claim_next`. |
| Observation reuse | 부분 구현 | Planner context includes prior facts and intent states; the Worker gets the stored state. No explicit cache keyed by target. |
| Stall detection | 부분 구현 | Only the Planner-failure case (see 5). |
| Independent intent completion check | 구현 완료 | See 4. |
| Re-plan after verification failure | 부분 구현 | Refusal reason is visible to the Planner; whether a re-plan happens is the LLM's choice. No deterministic "re-plan required" rule. |
| Request for extra verification | 미구현 | No path where verification asks the Planner for more evidence. |
| Goal-based termination | 구현 완료 | `done` when no open goal; also deadline, token budget, operator stop, provider failure, policy block. |
| Default Max Step removed | 구현 완료 (with a ceiling) | `max_steps=None` → unbounded, but a hard-coded `max_steps_ceiling=1000` ends the run as `safety_step_limit`. Explicit `max_steps` is still honoured. |
| Avoiding needless LLM calls | 부분 구현 | Planner is called only on new observation, first run, heartbeat or deadline; `planner_coalesce_seconds` merges bursts. Skipped when a single open goal can be proved by an expected status (`planner.py` ~506). |

Fixed-list parallel execution vs adaptive orchestration: what exists today is **dependency-aware parallel
execution of intents that an LLM Planner keeps adding**. It is adaptive in that the Planner re-plans on
results. The adaptivity lives in the model's judgement, not in deterministic goal/cost/risk logic.

## 3. Agent roles (Phase 3)

| Role | Verdict | Reality |
|---|---|---|
| Strategy Agent | 구현 완료 | `agent/planner.py : AssessmentPlanner` with its own system prompt ("the sole Planner"). Alternative non-LLM planners live in `planner/`. |
| Pentest Agent / Worker | 부분 구현 | `tools/worker_dispatch.py : WorkerToolDispatcher` runs only allowed read-only tools through ActionBoundary and contains no model call. The Worker closure in `agent/runner.py` was not fully traced here; no separate Pentest prompt was found. |
| Verification Agent | 미연동 | `verification/` holds `RuleBasedVerifier` (rules) and `HybridVerifier` (`semantic.py`, own prompt). Runner wires only the rule verifier, in shadow. Enforced mode refuses to start. |
| Deterministic Orchestrator | 구현 완료 | `TaskCoordinator` + `TaskStore` — no model calls. |

Independent *roles* (Planner, Verifier) are separate from Worker *instances* (`worker_count` slots running
the same Worker function). The Console also has a second launch path (`coordinator_client.py`, remote
Coordinator mode) that was not audited.

## 4. Existing feature wiring (Phase 5)

| Feature | Code | Called in a run | Mock-tested | Docker | Real model |
|---|---|---|---|---|---|
| Scope-aware RoE | `scope/*`, `runtime/policy_gate.py` | yes, via ActionBoundary | yes | not verified here | not verified here |
| Impact-aware RoE | `runtime/config.py : resolve_impact_policy`, `policy/` | yes | `test_impact_policy_contract`, `test_impact_experiment` | — | — |
| ActionBoundary | `agent/action_boundary.py` | yes (runner, worker_dispatch) | yes | — | — |
| HITL / AITL | `hitl/*`, `agent/aitl.py`, `apps/console/backend/runs/aitl_review.py` | yes | partial | — | — |
| Safe Proof | `verification/safe_proof.py` | yes; record reaches worker observations | `test_safe_proof`, `test_safe_proof_in_a_run` | — | — |
| Response Filter | `roe_rs/response_filter.py` | yes | `test_response_filter_safety`, `test_filter_failure_model_boundary` | — | — |
| Token Budget | `agent/run_usage.py`, `BudgetedProvider` in runner | yes (`token_budget_exhausted`) | `test_run_usage*` | — | — |
| Worker context isolation | `WorkerContext`; `tools/registry.py` capabilities | yes | `test_worker_capability` | — | — |
| EvidenceStore | `evidence/store.py`, `evidence_store.py` | yes | yes | — | — |
| Independent Gateway | `gateway/`, `apps/gateway/controller/`, `apps/console/backend/runs/gateway_closure.py` | yes (Console finalizes and seals) | `test_gateway_*` | not verified here | — |
| Intent completion verification | `intents/completion.py` | yes | yes | — | — |
| Finding verification (shadow) | `verification/verifier.py` | yes, shadow only | `test_verification_mode`, `test_rule_based_verifier` | — | — |
| Console and reports | `apps/console/backend/**` | yes | `test_orchestration_view`, `test_native_*` | not verified here | — |

Identifier correlation: `task_id`, `intent_id`, owner (`worker-1#N`), `action_key`, `evidence_id`, finding id
exist in the store. `run_id` is added by Console and `run_identity`. **`objective_id` and a stable
`attempt_id` were not found as fields in the Agent code**; `worker_id` is the `owner` string. The full
chain run → objective → intent → worker → attempt → action → evidence → finding is therefore **not**
carried end to end. `docs/GATEWAY_CORRELATION_CONTRACT.md` covers the Gateway side only.

## 5. Unconnected or legacy items

- VerificationAgent (enforced verification), `objective_id`, resource-conflict scheduling, goal/cost/risk priority, progress-based stall detection.
- `tempera.mission.*`, `tempera.db.tasks` (and `db.assets`), `agent/coordination.py`: re-export shims. `tempera.db.tasks` has more than 20 callers, so it is **not removable yet**.
- `agent/tools.py` and `agent/diagnostics.py` are empty files; `runtime/safe_orchestrator` exists only as a stale `.pyc`.
