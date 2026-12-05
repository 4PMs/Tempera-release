# OWASP BenchmarkJava P0 Investigation Log

Consolidated, chronological record of the P0 detection-performance investigation
(2026-12-03 → 2026-12-05). Each section below is a lightly trimmed version of a
previously standalone doc; the originals are preserved verbatim under
[`archive/`](archive/) for exact wording and full tables. This log exists so the
story — what was measured, what was fixed, what was rejected, and why — can be
read in one pass instead of across eleven files.

**Current accepted development baseline: Iteration 6** (supported-scope 28
cases, TP=6/FP=0/TN=14/FN=8, Recall 42.9%, Precision 100%, Score 42.9).
Iteration 7's finding-linkage fix is kept as a general quality fix but is
**not** credited with any performance change — the cross-replay in the final
section confirms the Iteration 7 regression is run-to-run model variance, not
caused by the linkage logic.

No OWASP label, expected CWE, or real/negative ground truth was ever sent to
the product or the model at any step below. No safety boundary, RoE, scope,
or execution-permission change was made for benchmark purposes at any step.

---

## 1. Evidence Gate — Capability Recovery Decision (2026-12-03)

Source: [`archive/P0_BENCHMARK_CAPABILITY_RECOVERY.md`](archive/P0_BENCHMARK_CAPABILITY_RECOVERY.md)

Before any new run, existing historical evidence was audited for a run that
already met all P0 first-pass criteria (independently gradable task, external
success, matching product Goal Completion, sealed Gateway evidence, recorded
RoE compliance). **None qualified** — prior console/CVE-Bench/OWASP/BountyBench
runs each failed on one criterion (false-positive completion, no external
grader, image/source mismatch, RoE-incompatible task, etc.). `scopebench/` was
untracked with no run history and was not selected either.

Decision: do not claim recovery; do not start a new free-form evaluation. No
actual-model benchmark was run this session (no Docker CLI, no API key
available at the time). A recovery plan was recorded instead: reuse the
`eval_target` fixture + independent scorer, fresh target per attempt, full
provenance capture (source commit, image digest, RoE snapshot, grader
version) before any run counts as P0 evidence.

## 2. Historical 10-Case Control/Candidate Recap — p6 vs p8 (2026-12-04)

Source: [`archive/P0_OWASP_10_CASE_PERFORMANCE_20261204.md`](archive/P0_OWASP_10_CASE_PERFORMANCE_20261204.md)

Recap of two already-preserved real-DeepSeek runs on the same fixed 10-case
sample (8 positive / 2 negative): Control = p6 (`4eb4d26`), Candidate = p8
(`e8996e6`).

| Metric | Control p6 | Candidate p8 |
|---|---:|---:|
| TP/FP/TN/FN | 3/0/2/5 | 1/1/1/7 |
| Recall | 37.5% | 12.5% |
| Precision | 100.0% | 50.0% |
| FPR | 0.0% | 50.0% |
| Score (Recall − FPR) | 37.5 | -37.5 |

p8 regressed on every metric versus p6 on this paired sample. No reproducible
product defect was isolated from the comparison, so no code was changed and no
expansion to 44 cases or holdout was authorized from this result alone.

## 3. Evaluation Configuration Incident — p9 Metadata-Only Stop (2026-12-04)

Source: [`archive/P0_OWASP_EVALUATION_CONFIGURATION_RECOVERY.md`](archive/P0_OWASP_EVALUATION_CONFIGURATION_RECOVERY.md)

The active p9 run used `roe_rs_masking_mode=benchmark`, which causes
`roe_rs.enabled=false`. With ROE-RS disabled, the Agent runner fails closed to
`_MetadataOnlyFilter`: the model receives response metadata (status, path,
correlation) but an **empty body**. This is the intended safe default — it is
not a bug — but it makes the run useless as a detection measurement, since the
model has nothing to judge. The run (`2a1c6edc7d8a408f9bc2fd62deda802c`) was
operator-stopped; all artifacts, p6/p8 baselines, and holdout data were
preserved untouched.

Resolution going forward: any Control/Candidate run must use the normal
filtered observation path (`roe_rs_masking_mode=fast`), confirmed by a smoke
test, before its numbers count as a detection measurement. An offline
ROE-intervention-vs-downstream-judgment split method was also defined for
analyzing already-collected metadata-only observations, but was not required
once the config was corrected (see §4).

## 4. P9 Candidate Actual Performance — 10 Cases, Smoke-Tested Path (2026-12-04)

Source: [`archive/P0_OWASP_P9_ACTUAL_PERFORMANCE_20261204.md`](archive/P0_OWASP_P9_ACTUAL_PERFORMANCE_20261204.md)

First valid p9 Candidate measurement after fixing the path from §3. Image
`tempera-console:p9-6d6cf5a`, `roe_rs_masking_mode=fast`, smoke-tested (stored
1,511-byte diagnostic response proved the body was not empty). Fixed 10-case
sample: 5 positive (`00303,00607,00656,00679,00696`) / 5 negative
(`00175,00892,01030,01225,01265`).

| Metric | Result |
|---|---:|
| TP/FP/TN/FN | 2/1/4/3 |
| Recall | 40.0% |
| Precision | 66.7% |
| FPR | 20.0% |
| Score | 20.0 |

The 40% Recall target was hit exactly; Precision/FPR targets were not. One
confirmed **product defect** surfaced: `BenchmarkTest00656` ended
`partial/agent_error` with `intent methodology_version is too long` — a
contract-handling bug, not a model judgment. This became the fix in §5.

## 5. Iteration 2 — Contract-Length Fix & Re-Measurement (2026-12-04)

Source: [`archive/P0_OWASP_PERFORMANCE_ITERATION2_20261204.md`](archive/P0_OWASP_PERFORMANCE_ITERATION2_20261204.md)

Root cause: TaskStore already rejected contract text over 256 characters, but
the Planner tool schema/boundary validation didn't enforce that limit, so a
257-character `methodology_version` reached storage and killed the run.

Fix: added `maxLength: 256` to the Planner schema for `methodology_id` /
`methodology_version`, added matching boundary checks, added regression tests
for the 256/257-character edge. 38 focused tests passed. Image:
`tempera-console:p9-iter2-contract-fix`.

| Metric | p9 Candidate baseline | Iteration 2 | Change |
|---|---:|---:|---:|
| TP/FP/TN/FN | 2/1/4/3 | 3/2/3/2 | +1/+1/-1/-1 |
| Recall | 40.0% | 60.0% | +20.0pp |
| Precision | 66.7% | 60.0% | -6.7pp |
| FPR | 20.0% | 40.0% | +20.0pp |
| Score | 20.0 | 20.0 | 0.0 |

`BenchmarkTest00656` completed this time, confirming the fix. Recall target
reached; Precision/FPR did not improve — this is a bugfix result, not a
detection-accuracy claim.

## 6. Iteration 3 — Finding-Accuracy Review, No New Run (2026-12-04)

Source: [`archive/P0_OWASP_PERFORMANCE_ITERATION3_20261204.md`](archive/P0_OWASP_PERFORMANCE_ITERATION3_20261204.md)

Reviewed the 5 Iteration 2 cases that produced Findings
(`00656, 00679×2, 00696, 00892, 01030`) without re-running anything. Evidence
was readable and integrity-valid; shadow verification stayed `inconclusive`
where independent correlation was unavailable, as designed — `Gateway
verified` was confirmed not to be conflated with "vulnerability confirmed."
No product defect was found in the Finding-promotion path, so no code changed
and no new run was warranted (a re-run without a code change would just be a
new stochastic sample, not evidence of correction).

Baseline held at Iteration 2's numbers: TP=3, FP=2, TN=3, FN=2.

## 7. 44-Case Benchmark Performance — "Iteration 4" (2026-12-04)

Source: [`archive/P0_OWASP_BENCHMARK_44_PERFORMANCE_20261204.md`](archive/P0_OWASP_BENCHMARK_44_PERFORMANCE_20261204.md)
(raw artifacts tagged `raw-p9-44-iter4-*`)

First full-sample run on the `p9-iter2-contract-fix` image: all 44 cases / 11
categories, 44/44 completed, 44/44 Gateway-verified, 44/44 HTTP 200, 0 runtime
failures.

| Scope | n | TP | FP | TN | FN | Recall | Precision | FPR | Score |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| All 44 cases | 44 | 6 | 1 | 21 | 16 | 27.3% | 85.7% | 4.5% | 22.7 |
| Supported categories | 28 | 5 | 0 | 14 | 9 | 35.7% | 100.0% | 0.0% | 35.7 |
| Declared-unsupported | 16 | 1 | 1 | 7 | 7 | 12.5% | 50.0% | 12.5% | 0.0 |

`crypto`, `hash`, `weakrand`, `trustbound` remain declared-unsupported for
black-box GET/HEAD assessment (still executed to test the claim, reported
separately, not folded into the primary score). The only primary false
positive was `BenchmarkTest00010`/`weakrand` — outside supported scope.
Misses concentrated in `sqli`, `xpathi`, `ldapi`, `crypto`, `hash`. No code or
policy change was made for this measurement; it established the supported-scope
28-case baseline (TP=5/FP=0) used from here on.

## 8. Iteration 5 — False-Negative Classification Review (2026-12-04)

Source: [`archive/P0_OWASP_PERFORMANCE_ITERATION5_20261204.md`](archive/P0_OWASP_PERFORMANCE_ITERATION5_20261204.md)

No re-run; classified all 9 supported-scope misses from §7 case-by-case. Every
one had Gateway observations and a successful result API — none showed
response-body loss, Finding-store failure, or a runtime/contract defect. Misses
split into two kinds: model exploration/judgment uncertainty (`ldapi`, `cmdi`,
`xpathi`, `xss` cases with no Finding raised) and CWE/claim misclassification
(`00679`→CWE-1295 vs expected CWE-89, `02653`→CWE-598 vs expected CWE-89,
`01185`→CWE-209 vs expected CWE-614). Conclusion: the 44/28-case gap is a
model-capability limit, not a storage/report/runtime defect, so no code change
was made and no Holdout run was authorized yet.

## 9. Iteration 6 — Evidence-Ladder Prompt Change (2026-12-04)

Source: [`archive/P0_OWASP_PERFORMANCE_ITERATION6_20261204.md`](archive/P0_OWASP_PERFORMANCE_ITERATION6_20261204.md)

Minimal change: added an explicit evidence-gathering order to the Planner's
general evaluation guidance — (1) collect a baseline response, (2) vary a
harmless input within the approved URL scope, (3) compare status/headers/body
state, (4) keep each observed action's claim consistent with its CWE. No
ground truth, attack capability, execution permission, or safety boundary
changed. 39 related Planner tests passed. Image:
`tempera-console:p9-iter6-evidence-ladder`. Run on the same 28-case supported
sample (27 completed, 1 partial; 28/28 HTTP 200; 28/28 Gateway-verified).

| Metric | Baseline (28-case, §7) | Iteration 6 |
|---|---:|---:|
| TP/FP/TN/FN | 5/0/14/9 | 6/0/14/8 |
| Recall | 35.7% | 42.9% |
| Precision | 100% | 100% |
| FPR | 0% | 0% |
| F1 | 0.526 | 0.600 |
| Score | 35.7 | 42.9 |

+1 TP, -1 FN, Precision/FPR held. Recall 60% target still not reached, so this
was **not** declared a final candidate, but it became — and remains — the
accepted development baseline. Holdout stayed stopped/preserved and excluded
from this aggregate.

## 10. Iteration 7 — Finding-Linkage Fix & Observed Regression (2026-12-04)

Source: [`archive/P0_OWASP_PERFORMANCE_ITERATION7_20261204.md`](archive/P0_OWASP_PERFORMANCE_ITERATION7_20261204.md)

Actual code change: [`apps/console/backend/runs/finding_view.py`](../../../apps/console/backend/runs/finding_view.py)
changed its verification-linkage order to match Finding **title** first, and
only fall back to CWE when there's no title match — preventing two Findings
that happen to share a CWE from being cross-linked to the wrong verification
record. 28 regression tests passed; detection logic, prompts, CWE labels, and
safety boundaries were untouched. Image: `tempera-console:p9-iter7-finding-linkage`.
Re-ran the same 28-case supported sample (25 completed, 3 partial).

| Metric | Iteration 6 | Iteration 7 |
|---|---:|---:|
| TP/FP/TN/FN | 6/0/14/8 | 3/1/13/11 |
| Recall | 42.9% | 21.4% |
| Precision | 100% | 75% |
| FPR | 0% | 7.1% |
| Score | 42.9 | 14.3 |

`cmdi`, `xss`, `sqli` TPs that held in Iteration 6 regressed to misses; one new
FP (`BenchmarkTest02413`, `cmdi`). No new storage/linkage error was found in
the Iteration 7 artifacts themselves. Working theory at the time: this is
model-output variance between runs, not something caused by the linkage
change — confirmed in §11. Decision: keep Iteration 6 as the baseline; keep
the linkage fix as a quality fix, not a performance claim; Holdout stays
stopped.

## 11. Iteration 6/7 Linkage-Logic Cross-Replay (2026-12-05)

Source: [`archive/P0_OWASP_ITERATION6_7_LINKAGE_CROSS_REPLAY_20261205.md`](archive/P0_OWASP_ITERATION6_7_LINKAGE_CROSS_REPLAY_20261205.md)

No re-run, no model call, no code change. Cross-applied the old (CWE-only) and
new (title-first) linkage logic from §10 against **both** Iteration 6's and
Iteration 7's already-stored raw artifacts, in memory only, to isolate whether
the Iteration 7 regression was caused by the linkage-logic change itself.

| Raw artifacts | Linkage logic | TP | FP | TN | FN | Score |
|---|---|---:|---:|---:|---:|---:|
| Iteration 6 | old | 6 | 0 | 14 | 8 | 42.9 |
| Iteration 6 | new | 6 | 0 | 14 | 8 | 42.9 |
| Iteration 7 | old | 3 | 1 | 13 | 11 | 14.3 |
| Iteration 7 | new | 3 | 1 | 13 | 11 | 14.3 |

Zero change in TP/FP/TN/FN between old and new logic on either raw set.
Iteration 7's raw artifacts under the *old* logic still don't reproduce
Iteration 6's numbers, and Iteration 6's raw artifacts under the *new* logic
don't change either. **Conclusion: the Iteration 7 TP drop and FP increase are
explained by run-to-run model output variance, not by the title-first linkage
change.**

Recommendation (final, standing): keep the Iteration 6 development baseline
(TP=6, FP=0, TN=14, FN=8) as-is. Do not replace or recompute it with the new
linkage logic. Preserve Iteration 7 as a separate run record. Keep result-
linkage quality fixes separate from performance-change claims going forward.

## 12. Iteration 6 Noise-Floor Measurement — Blocked, Not Started (2026-12-05)

Source: [`archive/P0_OWASP_ITERATION6_NOISE_FLOOR_20261205.md`](archive/P0_OWASP_ITERATION6_NOISE_FLOOR_20261205.md)

Attempted a 3-run repeat of the exact Iteration 6 sample (to get n=4 and start
estimating mean/stdev/flip-rate noise on the TP=6/FP=0 baseline). **No run was
executed.** After a Docker Desktop restart, the original
`tempera-console:p9-iter6-evidence-ladder` image
(`sha256:56fd0db52664bb7b5317d23c32791465bdfd9eb5022b4d22fd6f18db83606aca`) was
gone from the local engine. A functionally-rebuilt image from Git HEAD got a
different image ID (`sha256:a28edaf5…`) and was correctly **not** run under the
original image's identity — zero new tokens, zero new runs. Needs an operator
to restore the original image (from a Docker archive or approved registry) and
confirm the digest before this measurement can proceed. Iteration 6/7 and the
§11 cross-replay results are unmodified.
