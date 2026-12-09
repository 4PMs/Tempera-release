# Contract integrity and evaluation closure (p7)

## Numbers that must stay separate

| Quantity | Value | Meaning |
|---|---|---|
| Measured detection, baseline (p6, 44 cases, 1 Run each) | recall 22.7% (5/22), precision 83.3%, FPR 4.5% | the only live detection result |
| Independent verification | 0 of 11 findings verified; 11 inconclusive | unchanged |
| Offline CWE relabel of stored findings | 27.3% (6/22) | label change on one finding whose text says the injection is unproven (02037). **Not** a detection improvement, not a confirmed vulnerability |
| Offline model comparison | haiku/sonnet 5 TP, opus 4 TP, 0 FP | analysis accuracy over stored observations, not detection |

## Change under review
Only `agents/strategy/planner.py` (+10/-3) and `tests/test_planner_argument_tolerance.py`. The CWE relabel in the finding recorder was
reverted (see REPORT-capability-improvement.md section 2). No other file in the product tree was changed by this work.

## Contracts: what the change can and cannot touch
`tests/test_planner_argument_tolerance.py` (20 tests) pins, with and without a 900-char `purpose`:
- input validation: non-string/blank/missing `purpose`, unknown fields, empty or negative artifact name/offset, unknown method still rejected;
- Scope: other host, `http` instead of `https`, other port, userinfo, fragment are still refused and plan nothing (a refusal is recorded);
- execution limit: POST/PUT/DELETE still refused as a product limit;
- evidence references: the artifact-read intent contains only kind/name/offset; `purpose` is dropped, so it cannot reach evidence binding or approval cards;
- approvals/RoE are enforced after planning (boundary, policy gate) and are not touched by the diff.

## Report state audit (`state_audit.py`, `state-audit.json`, read-only on the 44 stored Runs)

| State | Where it comes from | Stored count |
|---|---|---|
| Agent Finding | `summary.assessment.findings` | 11 findings in 11 Runs |
| Product Confirmed | `report.json` finding `proof.state=confirmed` | 6 (the other 5 Runs have none in the report document, see below) |
| Independently Verified | post-run verdict `verified`, `counts_as_confirmed` | **0** |
| Inconclusive | post-run verdict | 11 of 11 findings |
| Goal Completed | `termination_reason=goal_completed` | 24 Runs (14 of them with no finding) |
| No Finding | no explicit conclusion is written when there are no findings (`assessment` is null) | 14 `goal_completed` Runs carry no "no finding" statement |
| No Executable Intent | `termination_reason=no_executable_intent`, status `partial`, `goal_success=false` | 14 Runs, none reported as completed |

Checked invariants (no violation found): no finding is shown as verified; `counts_as_confirmed` is false whenever the verdict is not
`verified`; every `no_executable_intent` Run is `partial` with `goal_success=false`; no Run without findings carries a finding conclusion.

Observed, **not changed** (outside this change; two are console/approval behaviour):
1. All 11 findings are `review_status=accepted` by `ai-auto` (approval mode auto) while independent verification is inconclusive. Product
   "accepted" is not Independently Verified; the verification column stays separate. Approval policy was not touched.
2. In 5 of 11 Runs (00618, 00679, 01030, 02037, 02086) the stored report document has no finding and zero severity counts although the
   assessment conclusion is `finding_confirmed`; the methodology list still names the CWE. Cause not investigated.
3. A Run that completes with no finding states no negative conclusion; `goal_completed` there means coverage was finished, not that the target is clean.
4. 02086: the finding's claim is `http_status` 200, which cannot support a CSP-header weakness. Left as agent claim, inconclusive.

## Test run and source version
See `TEST-RUN.md`.
