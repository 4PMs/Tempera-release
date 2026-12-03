# Phase 4: Capability Contract & Objective Feasibility

Base: origin/main `9b045d3` plus the uncommitted changes listed in section 6. Model: DeepSeek `deepseek-chat` (provider reported
`deepseek-flash`), isolated synthetic target, Fast ROE-RS, no operator gate in the evaluation Console.

## 1. Capability contract
Supported in a Run: GET/HEAD reads of one operator-approved origin (`scoped_http_get`) and diagnostic artifact reads. Defined once
in `tempera/agents/capability.py`, written into every Run result as `capability_contract`, and checked against the Strategy tools
and the Pentest Agent's tool set in `tests/test_objective_feasibility.py`. Implemented but not connected (typed `http_request`,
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
