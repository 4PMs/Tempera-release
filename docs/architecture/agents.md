# The three Agents: what each one is, and what was actually verified

Facts below come from the code at `dea77ad` and from the runs named in each row. "Scripted" means a scripted model
and a local throw-away target; "mock Docker" means `tests/e2e/docker_e2e.py` (mock planner and screener, real Console,
Gateway Controller, runner, ActionBoundary). **No real LLM has been run against any of this.**

## Roles

| Role | Class | Model calls | Reads | Writes | Reaches the target |
|---|---|---|---|---|---|
| Strategy | `agents/strategy/planner.py : AssessmentPlanner` | Yes: one planning call per round, own system prompt, metered as `planner` | task graph, objective ledger (coverage gaps), filtered facts, verification feedback, stall notice | intents (with contract, `objective_id`, `covers`), goal proofs, finding proposals | No |
| Pentest | `agents/pentest/agent.py : PentestAgent` | **Only the pre-execution constraint self-check**, and only when operator allow/deny constraints exist. Execution itself is deterministic | one intent and a bounded context for it | `WorkerResult` (facts, state, reason) and stored observations | Yes: `scoped_http_get` (GET/HEAD) and `http_request` (OPTIONS, POST, PUT, PATCH, DELETE), plus `diagnostic_read_artifact`, all only through ActionBoundary. `http_request` is allowed by default in the general product and does not depend on `capability_only`; only `scoped_http_write` is isolated to the capability-only CVE-Bench run |
| Verification | `agents/verification/agent.py : VerificationAgent` | None by default. A model is asked only for a free-text completion condition and only when `verification.intent_semantic` is on; findings only in shadow with `verification.finding_semantic` | intent contract and stored observations (not the Worker's reasoning) | a report: verdict, reason, evidence_refs, missing_evidence, verification_limits, request_more | No. Holds no boundary, dispatcher or transport |
| Orchestrator | `orchestration/coordinator.py : TaskCoordinator` + `TaskStore` | None | everything stored | scheduling, leases, admission, termination | No |

All four may share one model and always share the one run token budget; usage is reported per role (`by_role`).

## Is the Pentest role real, or a renamed Worker?

It is the existing Worker given an explicit contract (inputs, outputs, tool allow-list, no authority over goals, findings or
its own completion). It does **not** add a model call, a tool or any permission. There is no overlap with Strategy:
Strategy decides *what* to read (URL, method, purpose, contract); Pentest only performs that read. A Pentest that chose
its own actions would duplicate Strategy and add execution authority, so none was added.

What this structure can and cannot evaluate: it does bounded, scope-checked HTTP reads via `scoped_http_get`
(GET/HEAD) and judges them against stated conditions. Through `http_request` it can also issue OPTIONS and the
state-changing methods (POST, PUT, PATCH, DELETE); each of those still goes through ActionBoundary, RoE, Scope,
Impact Policy and operator approval before anything is sent — `http_request`'s functional support for these methods
is not gated by `capability_only`, only their execution authorization is. It does not log in, follow multi-step
flows, or fuzz. Whether that is enough to assess a customer goal depends on the goal and on a real model's
planning, **which has not been measured**; the mock Docker run only shows the mechanics work.

## Finding verification vs intent completion

- Intent completion (`judge_completion` through `VerificationAgent.verify_intent`): did the stored observations meet this
  intent's contract? It decides whether an intent is `done` or `blocked`, and so whether coverage is credited.
- Finding verification (`RuleBasedVerifier`, optionally `HybridVerifier`): is a *Finding* supported by independent
  evidence? Shadow only. `HybridVerifier` asks a model only after the rules were inconclusive **and** integrity, independent
  provenance and correlation all passed, and it can only add VERIFIED to a shadow record. Without Gateway events the gate
  fails and no model is called (tested). Neither verifier changes a Finding's stored status; `enforced` is still refused.

## Persistence

`verification_reports` in the run's own TaskStore holds the feedback shown to Strategy after a refusal and the semantic
verdict keyed by the observations it was based on. A new process reads it back (tested); the same evidence is never sent
to a model twice; an uncertain or unavailable verdict is not cached, so it may be retried.

## Verified, and not

| Item | Scripted | Mock Docker | Real model |
|---|---|---|---|
| Three roles called in a run; per-role usage | yes | strategy 8 calls, pentest 5 executions (0 model calls), verification 5 judgements (0 model calls) | not run |
| Parallel Workers | yes | `page-a` and `metrics` overlapped in the target's own log | not run |
| Independent Gateway evidence | yes (tests) | sealed manifest, `integrity: verified`, 5 events | not run |
| Verification refusal | yes | `page-b` refused by condition | not run |
| Report endpoint | yes | returns for the run; no findings because the mock planner reports none | not run |
| Objective coverage driving scheduling in the Console | yes | **not exercised**: Console run requests have no field for coverage items, so every score was equal (11.0) | not run |

## Open items

- The Console run form cannot define `goal.objectives` coverage yet; until it can, coverage-based scheduling only applies
  to runs configured outside the Console.
- Console frontend: the new panel is read-only data from `/api/runs/{id}/orchestration`; no browser rendering test was run.
- `ARCHITECTURE.md` and `implementation-matrix.md` were being edited by another session; this file was added instead of
  editing them. Move or merge its content when that work lands.
- No module under `agent/`, `scope/`, `roe_rs/`, `tools/`, `executor/` or `router/` was moved: none had a boundary confirmed
  as this task's own. The Strategy move (`agents/strategy`) keeps an alias at the old import path.
