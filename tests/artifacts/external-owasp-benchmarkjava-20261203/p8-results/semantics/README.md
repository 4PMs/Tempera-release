# Verification semantics, planner diagnostics, paired statistics

Stored p6/p8 originals, scores and the scorer (`analysis.py`) are unchanged. Nothing was re-run.

## State map (where each state lives)
| State | Field | Established fact | NOT established |
|---|---|---|---|
| Agent Reported | `summary.assessment.findings[]` | the agent filed it | anything |
| Evidence Integrity | Gateway manifest `verified`, `gateway-closure` integrity `ok`, `finding_view.evidence_integrity` | stored evidence matches the sealed export | that a finding is right |
| Run-time Verification | in-run (shadow) verdict: `finding-verification.json` `findings[].verdict`; now `verification_state` / `runtime_verification_state` | rule check with agent-only provenance (inconclusive by construction) | independence |
| Post-run Independent **Observation** Verification | `finding-verification.json` `post_run`; now `postrun_observation_state` (+ `postrun_observation_scope`) | the text/status the agent cited is in Gateway-captured traffic (`traffic_backed`) | the weakness, the CWE, exploitability, impact |
| Vulnerability Validity | no field. `independent_verification` is true only for a post-run `verified` verdict above `traffic_backed`, which the verifier never produces | — | — |
| AI Accepted | `assessment.review_status=accepted` + `reviewed_by=ai-auto`; weakness review `reviewed_by=ai-auto` | an AI judge accepted | human approval, verification |
| Human Accepted | the same fields with a person | a person accepted | (none in the 44+44 Runs) |

## What changed (code)
- `runs/finding_view.py`: `verification_state` is the run-time verdict only and is no longer overwritten by the post-run verdict. Added `runtime_verification_state`, `postrun_observation_state`, `postrun_observation_scope`, `postrun_observation_available`, `postrun_observation_counts`. `independent_verification` is no longer true just because a post-run row exists. **This is a data-contract change**: a consumer that read `verification_state == verified` or `independent_verification` for post-run rows now sees `inconclusive` / `false`. The compiled UI reads these two fields (its "독립 검증" badge disappears for observation-only rows); no UI code was changed.
- `app.py` (Run report integration table): "Run-time Verification" and a separate "Post-run Gateway Observation Check (cited observation only; vulnerability and CWE not established)" row; "Independent Verification" is labelled vulnerability level.
- `runs/finding_verification.py`: docstring only (its counts are run-time).
- Not changed: scorer tiers, verifier rules, Gateway, frontend bundle (the evidence-links "독립 검증" badge is evidence provenance, see below), approval/RoE.
- Replay over the 88 stored payloads (`replay_finding_view.py`): run-time and post-run states both preserved exactly as stored (p6 11 inconclusive / 11 post-run verified; p8 12 inconclusive + 1 refuted / 11 verified + 1 refuted + 1 inconclusive); `independent_verification` true for 0; no `verification_state=verified`.

## Scorer (unchanged, described)
`analysis.py` tier `verified` reads the run-time layer only, so "verified = 0" in the p6/p8 score files is the run-time layer, not "no Gateway confirmation". Per-layer counts: `../rca/verification-layers.json`.

## Planner diagnostics
RCA correction: of the 25 p8 rejections, 10 are `refused-*.json` records that **do** store a reason (out-of-scope or invalid URL: the safety boundary refusing as designed), 14 `tool-arguments-*.json` have `field_errors`, and 1 (arguments not valid JSON) had neither: no reason on disk. p6: 7 / 70 / 1. Fix: `tool-arguments-*.json` now also stores the validator's own fixed message in `reason` (3 lines in `planner.py`). Input validation, scope, methods and RoE are unchanged. The `validation-*.txt` path (model text only) could not be triggered with the existing tooling in any stored Run and was left unchanged. No reason is inferred for the stored Runs.

## Exact McNemar (paired by case, `mcnemar.py`, `mcnemar.json`)
| Question | only p6 | only p8 | exact p (two-sided) | smallest p reachable with that many discordant pairs |
|---|---|---|---|---|
| Detected (22 vulnerable cases) | 3 | 1 | 0.625 | 0.125 |
| False positive (22 safe cases) | 0 | 4 | 0.125 | 0.125 |
| Correct classification (44) | 7 | 1 | 0.070 | 0.0078 |
Unpaired Fisher (earlier): recall 0.698, FPR 0.185. Non-significance is not evidence that p6 and p8 perform the same: with 4 discordant safe cases the test cannot go below 0.125 at all, the sample is 22 + 22, and each case was run once. The accuracy row was not pre-specified; three looks were taken and no multiplicity correction was applied.

## Not settled
Whether the evidence-links "독립 검증" badge should be relabelled (frontend text); whether the verifier should ever produce a vulnerability-level verdict (design); whether the run-time layer can read Gateway evidence (it is sealed only after the Run, per design docs, not tested here).
