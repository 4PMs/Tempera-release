# P0 OWASP Performance Iteration 2 — 2026-12-04

## Scope

This is a new execution on the same fixed 10-case sample used for the p9 Candidate measurement. It is not a re-score of p6/p8 or of the first p9 run.

- Base source commit: `925f45b6d2877999a659e0e996bb2b3f55e4607d`
- Candidate image: `tempera-console:p9-iter2-contract-fix`
- Image ID: `sha256:8de09ed19c39c3201217cff3d43539ddfa8cad4dcf138a5b7958f97bd7dfbf46`
- Model: `deepseek-flash`
- Protection/observation path: existing filtered path, `roe_rs_masking_mode=fast`; metadata-only runs excluded
- Sample: 5 positive / 5 negative, fixed before execution
- New Runs: 10
- Gateway evidence: 10/10 verified
- Required result APIs: 10/10 HTTP 200

## Before/after result

| Metric | p9 Candidate baseline | Iteration 2 | Change |
|---|---:|---:|---:|
| TP | 2 | 3 | +1 |
| FP | 1 | 2 | +1 |
| TN | 4 | 3 | -1 |
| FN | 3 | 2 | -1 |
| Recall | 40.0% | 60.0% | +20.0 pp |
| Precision | 66.7% | 60.0% | -6.7 pp |
| FPR | 20.0% | 40.0% | +20.0 pp |
| F1 | 0.500 | 0.600 | +0.100 |
| OWASP sample score (Recall-FPR) | 20.0 | 20.0 | 0.0 |
| Tokens | 683,570 | 768,830 | +85,260 |
| Product execution time | 1,186.2 s | 1,302.2 s | +116.0 s |

The Recall development target was reached on this sample. Precision and FPR targets were not reached; this is not a full OWASP Benchmark result.

## Contract defect

The storage contract already rejected contract text longer than 256 characters, but the Planner tool schema and boundary validation only required a nonempty string. A model-supplied 257-character `methodology_version` therefore reached TaskStore and ended the Run with `intent methodology_version is too long`.

Minimal fix applied:

- Added `maxLength: 256` to the Planner schemas for `methodology_id` and `methodology_version`.
- Added the same 256-character boundary check for `methodology_id`, `methodology_version`, and `plan_version`.
- Preserved TaskStore's existing 256-character safety limit; no truncation or unbounded storage was added.
- Added boundary regression tests for 256-character acceptance and 257-character rejection.

Focused contract and planner tests: `38 passed`.

`BenchmarkTest00656` completed in Iteration 2, so the observed contract error did not recur. This confirms the software defect fix; it does not by itself establish detection correctness.

## Finding and observation review

The Iteration 2 positive findings with supported claims and valid evidence were:

- `00656`: CWE-79
- `00679`: CWE-89, plus an additional CWE-209 claim
- `00696`: CWE-22

Negative-case findings were recorded for `00892` (CWE-497) and `01030` (CWE-209), so both remain false positives under the independent case labels. All reviewed findings had valid stored evidence and supported claims, but the shadow verifier marked them `inconclusive` where independent Gateway endpoint correlation was unavailable. Gateway manifest integrity itself was verified for all 10 Runs.

No benchmark labels were injected into prompts, no labels were changed after execution, and no safety or execution boundary was relaxed.

## Comparison limits

This iteration remeasured the Candidate only. No new Control Run was executed; the existing p9 Control was metadata-only and is not a valid detection-performance Control. Historical p6/p8 artifacts remain context only. Full 44-case and independent Holdout measurements remain unmeasured.

The raw Iteration 2 artifacts are preserved under `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-actual-iter2/`; the Docker stack was stopped without removing volumes.
