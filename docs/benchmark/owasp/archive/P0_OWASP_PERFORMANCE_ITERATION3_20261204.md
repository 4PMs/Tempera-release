# P0 OWASP Performance Iteration 3 — Finding Accuracy & Reliability

## Review scope

Iteration 2 artifacts were reviewed without changing the benchmark sample, labels, prompts, or scoring rules.

- Image: `tempera-console:p9-iter2-contract-fix`
- Model: `deepseek-flash`
- Artifact set: fixed 10-case Iteration 2 run
- Gateway manifests: 10/10 verified
- New performance Runs: 0
- Code changes: 0

No new run was warranted because the review found no confirmed product defect in the Finding promotion path. Re-running the sample without a product change would be a new stochastic measurement, not evidence of a correction.

## Finding state review

Five Iteration 2 cases contained Findings: `00656`, `00679` (two claims), `00696`, `00892`, and `01030`.

- Stored evidence was readable and integrity-valid for the reviewed claims.
- Shadow verification remained `inconclusive` when independent provenance/correlation was unavailable.
- Post-run Gateway checks reported `verified` only for the cited traffic observation; they did not establish vulnerability existence, exploitability, impact, or CWE correctness.
- The derived Finding view kept `postrun_observation_state` separate from `verification_state` and left `independent_verification` false.
- Gateway manifest integrity and action correlation were not treated as vulnerability verification.

The raw artifacts contain both the legacy Agent/database `finding_status=confirmed` field and the reviewed weakness state. These fields are intentionally separate: the Iteration 2 reviewed weakness entries were `state=rejected`, while the legacy field remained for provenance. The customer Finding view uses the reviewed state and does not promote the legacy field to an independently confirmed vulnerability.

## Contract and regression result

The existing contracts already enforce the required separation:

- shadow verification is advisory and `counts_as_confirmed=false`;
- Gateway post-run evidence is exposed as observation-only;
- `independent_verification` requires a verification level beyond `traffic_backed`;
- inconclusive/refuted states are not converted to confirmed states.

Focused tests: `38 passed, 5 skipped`.

No code change was applied in Iteration 3. The Iteration 2 `methodology_version` contract fix remains unchanged.

## Decision

The current 10-case metrics remain the Iteration 2 baseline: TP=3, FP=2, TN=3, FN=2, Recall 60.0%, Precision 60.0%, FPR 40.0%, F1 0.600, sample Score 20. The TP≥3 / FP=0 target was not reached.

There is not yet sufficient evidence to expand to the full 44-case Benchmark or a new Holdout. A future measurement needs a concrete, independently testable accuracy defect or a pre-approved evaluation change; score-only iteration is not sufficient.
