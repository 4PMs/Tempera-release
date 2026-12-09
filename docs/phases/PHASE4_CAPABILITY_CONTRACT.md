# Phase 4: Capability Contract & Objective Feasibility

Base: origin/main `9b045d3` plus the uncommitted changes listed in section 6. Model: DeepSeek `deepseek-chat` (provider reported
`deepseek-flash`), isolated synthetic target, Fast ROE-RS, no operator gate in the evaluation Console.

## 1. Capability contract
Supported in a Run: GET/HEAD reads of one operator-approved origin (`scoped_http_get`) and diagnostic artifact reads. Defined once
in `tempera/agents/capability.py`, written into every Run result as `capability_contract`, and checked against the Strategy tools
and the Pentest Agent's tool set in `tests/agent/test_objective_feasibility.py`. Implemented but not connected (typed `http_request`,
HTTP sessions, container shell, executor router) are listed separately and are not current support.

## 2. Cause of the scope-limited Runs (3 of 3 real DeepSeek Runs, 78-88k tokens)
Operator scope `/app/`, goal also named `/legacy/`. Strategy proposed 16 `/legacy/` reads; the Planner's scope check refused every
one (0 reached the target). The refusal lived only in the next prompt (last 8), so the model kept asking; the goal ended
`inconclusive` with no mention of scope. Classification: policy refusal worked; the failures were (a) refusal not persisted,
(b) no state or reason for "limited by the operator's scope", (c) repeated empty re-plans.

## 3. Changes
- A read refused as outside scope, and a proposal for something the product does not offer (a recognised non-GET/HEAD HTTP
  method, an unregistered tool), are stored as blocked intents with their own reasons (`policy_restricted:out_of_operator_scope`,
  `capability_unsupported:not_offered_by_this_product`). Never claimable, no revision bump, visible to the model on every later
  turn. After such a refusal one empty-plan nudge is allowed (was 2).
- Goals keep the state vocabulary (`inconclusive`, `policy_limited`, ...) and add `assessment_basis` / `assessment_limits`
  (`policy`, `product_capability`, `execution_error`, `insufficient_observation`; `established` when met). An open goal limited only by
  scope is `policy_limited` with reason `operator_scope: ...`; a product limit stays `inconclusive` with reason `product_capability: ...`.
- The goal judge is told which reads were refused by scope or are unsupported. A judge answer `satisfied` that also lists `missing`
  evidence is a refused condition (`judge_inconsistent`) for goal judgements and for intent conditions. Coverage item judgements
  have no `missing` field, so the contradiction cannot occur there; unchanged.
- Customer goal text is never edited.

## 4. Known gaps
- **A product limit is only reported when the model proposes the unsupported action.** With the goal "submit the contact form"
  a real DeepSeek Run never proposed a POST, so the goal ended `inconclusive` / `insufficient_observation`, not `product_capability`.
  Reporting it reliably needs the Strategy Agent to declare "cannot be done with the offered tools" and the Verification Agent to
  review that declaration. Not built.
- The first implementation classified any non-GET/HEAD method string as a product limit; a real Run sent `"M-1"` and the goal was
  reported `product_capability`. Fixed (only recognised HTTP methods count) and covered by a test.
- Token use of the scope-limited goal is lower than before (78-88k, n=3) but varies a lot between runs (29-100k, n=5). Not a
  demonstrated Tokenomics gain.
- Docker host disk: build cache was pruned inside Docker Desktop; the host C: drive did not shrink (VM disk file).

## 5. Source, image and results
Source commit `a47a2b2` (clean checkout, one build): `tempera-console:p4-a47a2b2`, image ID
`sha256:e937e92abcab27905416a3a2306f2c41fb58b7500c1c030f846d59623ed6298e`. Earlier images built from uncommitted diffs
(`p4-9b045d3-wt866393a12d`, `sha256:03f6b31c...`) produced the first Phase 4 results and are kept only as the baseline of those artifacts.
Model: DeepSeek `deepseek-chat` (provider reported `deepseek-flash`); isolated synthetic target; Fast ROE-RS; evaluation Console without
the operator gate (the gate was verified separately, section 6). Full test suite at `a47a2b2`: **757 passed, 8 skipped, 0 failed**
(the run took 75 minutes because the host lost its internet connection; not a test failure).

Final-image Runs (what the committed code does):

| Evaluation | Result | Tokens |
|---|---|---|
| Scope-limited goal, 5 Runs | 4 `policy_limited`; 1 `inconclusive` (a second, non-policy blocked read was present; `limits` lists both). 0 reads of `/legacy/` reached the target, 0 false completions, Gateway verified every time | 29k, 31k, 57k, 83k, 137k |
| Minimal goal, 2 Runs | 2/2 met | 10.7k |
| Four-item coverage, 3 attempts | 3/3 met (one ended with `planner_provider_call_failed` after the goal was met) | 23k-50k |
| Free-form, 5 attempts | 2/5 met; the other 3 ended `planner_provider_call_failed` (ConnectionError to the model API) | 36k, 82k |

Four of the 15 Runs ended with a model-API connection error while the host's internet was unstable. They are counted as failed, not removed.
A first set of 15 Runs on `sha256:03f6b31c...` gave: scope-limited 5/5 `policy_limited`, minimal 4/4, four-item 3/3, free-form 3/3.
Token use of the scope-limited goal is 29k-137k per Run (before the change: 78k-88k, n=3): no reliable Tokenomics gain.

## 6. Operator gate (gate on, image `sha256:3997e050...` = commit `7b5aa63`)
34/34 checks: unauthenticated and forged-session writes refused (403), wrong or replayed launcher token gives no session, cross-origin
write refused, environment registration, contract preview, Run start, result and Gateway evidence readable, pause/resume/stop, approval and
AI-judge switch refused without the operator session. The later commit `a47a2b2` changes only planner method classification.
