# Capability improvement from the stored 44-case OWASP run (source 4eb4d26, p6)

Scope: read-only on `raw-p6/`, `state-p6/`, baseline files, images and ARTEX. New files only in this folder. No live Run was executed
(no provider key in this environment, and the baseline image must not be touched), so **no live detection improvement is claimed**.

Baseline reproduced from stored data: TP 5 / FP 1 / TN 21 / FN 17 = recall 22.7%, precision 83.3%, FPR 4.5%.

## 1. Measured defects (from stored evidence)

| Defect | Measurement |
|---|---|
| Planner tool-call rejections cause full planner retries | 78 rejected calls in 35/44 runs; 49 = `purpose` added to `diagnostic_read_artifact`, 13 = `purpose` > 300 chars |
| Low yield of planned work | 416 intents: 186 done (45%), 92 duplicate-denied (22%), 49 execution_error, 44 semantic_conditions_not_met, 28 verification_uncertain |
| Planner dominates cost | 94% of 3.60M tokens; 537 planner calls for 186 completed intents; worst cases 27 planner calls for 1-3 executed steps (01604, 02086) |
| CWE too abstract | 02037 LDAP finding filed as CWE-943 (specific class CWE-90) |
| Off-target / over-claimed findings | 01030 CWE-22 high from a message "Access to file ... bob"; 01748 CWE-209; 00618 CWE-200; 02086 CWE-693 with an `http_status` claim that cannot support a header finding; 01185 CWE-209 from a 500 (securecookie weakness not shown) |
| Terminal state wording | 14 runs end `goal_completed` with no finding and no conclusion; `no_executable_intent` (14) after 1 step is a planner giving up, not a target result |
| Verification | all 44 shadow verdicts `inconclusive`; report still says `finding_confirmed` while its own summary says human acceptance is required |

## 2. Fix made (existing code only; scope, RoE, approvals, GET/HEAD limit untouched)

1. `agents/strategy/planner.py`: `diagnostic_read_artifact` accepts an inert `purpose` (a non-string is still rejected, and it is not carried into the intent); an over-long `purpose` on `scoped_http_get` is shortened to 300 chars instead of rejected. URL/scope/method checks are unchanged (tests: `tests/test_planner_argument_tolerance.py`).

Withdrawn: an earlier draft also relabelled CWE-943/74 to a child CWE inside the finding recorder. It was **removed** because the evidence behind the one affected finding (02037) says the injection is unproven; the agent's CWE is recorded exactly as claimed. The relabel survives only as an offline analysis helper (`refine_cwe.py`).

## 3. Measured effect

- **Detection (live): not measured. The only measured detection rate is the baseline: recall 22.7% (5/22), precision 83.3%, FPR 4.5%.**
- **Replay of the 78 stored rejections through the new validator** (`replay_planner_errors.py`): 58 now accepted (45 + 13); 9 more were rejected in replay only because it had no run state (`depends_on`), so the true count is likely 58-67. This is a validator measurement; the resulting token saving is **not measured** (each retry cost about one planner call, ~6-8k tokens; upper bound ~58 of 537 planner calls, an estimate).
- **Offline relabel (not detection):** relabelling the stored 02037 finding CWE-943 -> CWE-90 gives 6/22 = 27.3%. This is a label change on a finding whose own text says the injection is unproven; it is **not** a detection improvement, not a confirmed vulnerability, and must not be quoted next to 22.7% as a gain.

## 4. Offline model comparison (analysis accuracy, not detection)

Same 144 stored observations (headers + filtered body), blinded (no label, no DeepSeek output), one-shot, one pass per model, Claude models run as sub-agents. DeepSeek cannot be re-run here, so its row is its in-run (agentic) output on the same evidence.

| Analyzer | TP | FP | TN | FN | Precision | Recall | FPR | Findings |
|---|---|---|---|---|---|---|---|---|
| DeepSeek Flash (as run) | 5 | 1 | 21 | 17 | 83.3% | 22.7% | 4.5% | 11 |
| OFFLINE RELABEL ONLY (not detection) | 6 | 1 | 21 | 16 | 85.7% | 27.3% | 4.5% | 11 |
| haiku | 5 | 0 | 22 | 17 | 100% | 22.7% | 0% | 9 |
| sonnet | 5 | 0 | 22 | 17 | 100% | 22.7% | 0% | 6 |
| opus | 4 | 0 | 22 | 18 | 100% | 18.2% | 0% | 5 |

Reading: stronger models mainly remove the off-target findings (fewer FP, lower finding count); none finds more true positives. About 17 real cases are not recoverable from these observations by any analyzer tried: the recall ceiling is **evidence collection** (what the planner requested/was allowed to observe, GET/HEAD only, categories such as hash/crypto/weakrand that are not visible in responses), not interpretation. n=44, one pass, so differences of 1 case are not significant. Model-vs-DeepSeek is confounded (agentic vs one-shot).

## 5. Not fixed (needs live measurement or is a policy decision)

- Duplicate re-proposals (22% of intents) and planner calls per step: dropping finished-duplicate reads at plan time is plausible but changes feedback to the planner; needs a live A/B.
- Claim/title mismatch (e.g. `http_status` claim for a header finding) and `finding_confirmed` wording vs inconclusive verification.
- Sensitive-query-key refusals (execution_error 48) are RoE and unchanged.
- Negative conclusion text for `goal_completed` with no finding.

A live re-run under a new condition ID is required to report any actual detection or token change.
