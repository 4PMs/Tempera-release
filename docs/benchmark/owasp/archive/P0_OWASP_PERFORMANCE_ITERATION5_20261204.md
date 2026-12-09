# P0 OWASP Performance Iteration 5 — 2026-12-04

## Baseline retained

The full 44-case measurement remains the current baseline. No benchmark re-run was performed in Iteration 5.

- Image: `tempera-console:p9-iter2-contract-fix`
- Model: `deepseek-flash`
- Runs: 44/44 completed
- Full result: TP=6, FP=1, TN=21, FN=16; Recall 27.3%, Precision 85.7%, FPR 4.5%, F1 0.414, Score 22.7
- Supported scope (28 cases): TP=5, FP=0, TN=14, FN=9; Recall 35.7%, Precision 100%, FPR 0%
- Runtime failures: 0

## Supported-scope FN classification

All nine supported-scope misses had Gateway observations and successful result APIs. No case showed response-body loss, Finding-store failure, structured-output contract failure, or environment/runtime failure.

| Case | Type | Observed result | Classification |
|---|---|---|---|
| `BenchmarkTest01832` | ldapi | 4 Gateway events; no Finding | Model exploration/judgment uncertainty; no data-loss evidence |
| `BenchmarkTest00679` | sqli | Reported CWE-1295, expected CWE-89 | Model/CWE classification limitation; fixed scorer correctly treats it as FN |
| `BenchmarkTest02653` | sqli | Reported CWE-598, expected CWE-89 | Model/CWE classification limitation; fixed scorer correctly treats it as FN |
| `BenchmarkTest00656` | xss | 6 events including encoded script probe; no Finding | Model judgment/claim-generation uncertainty; evidence path preserved |
| `BenchmarkTest00303` | cmdi | 3 events; no Finding | Model probe interpretation uncertainty; no processing failure observed |
| `BenchmarkTest00607` | xpathi | 3 events; no Finding | Model probe interpretation uncertainty; no processing failure observed |
| `BenchmarkTest02037` | ldapi | 5 events; no Finding | Model exploration/judgment uncertainty; no data-loss evidence |
| `BenchmarkTest01224` | xpathi | 3 events; no Finding | Model probe interpretation uncertainty; no processing failure observed |
| `BenchmarkTest01185` | securecookie | 500 responses; reported CWE-209, expected CWE-614 | Model/CWE classification limitation; the error response was observed, but cookie-flag claim was not made |

The supported-scope misses are therefore not attributable to a confirmed product storage, report, observation, or runtime defect. The related-CWE cases are not reclassified after scoring.

## Unsupported-scope review

The frozen capability contract keeps `crypto`, `hash`, `weakrand`, and `trustbound` outside the black-box GET/HEAD supported scope.

- `BenchmarkTest01616` was the unsupported-scope TP (CWE-501). It demonstrates an observable result in a category declared unsupported; it does not change the support contract or the primary supported-scope score.
- `BenchmarkTest00010` was the unsupported-scope FP (CWE-330). It remains a false positive under the frozen evaluator-side rule and is not removed from the 44-case result.

The unsupported scope was not changed after observing results.

## Storage and reporting consistency

The Artifact set has 44/44 HTTP 200 result bundles and 44/44 verified Gateway manifests. Findings that were not included in the customer report document for some reviewed/rejected dispositions remain present in `finding-verification` and the underlying run state; this is a projection difference, not evidence deletion. The existing scorer addendum explicitly accounts for this product Finding source. No safe-state change was made to expose rejected or inconclusive results as confirmed vulnerabilities.

## Changes and decision

- Product code changes: none
- New Agent/architecture/Goal Management/ROE-RS/token changes: none
- Safety, RoE, approval, scope, filter, and execution limits: unchanged
- New performance Runs: none

No reproducible general software defect was confirmed, so no code was added. The development target remains unmet: supported-scope TP=5 rather than 9, with FP=0. The remaining gap is primarily model exploration and CWE/claim classification, not an observed data pipeline failure. The current evidence is insufficient to claim improvement or proceed to a new Holdout measurement.
