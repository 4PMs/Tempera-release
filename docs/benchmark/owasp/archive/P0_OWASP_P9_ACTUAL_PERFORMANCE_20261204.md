# P0 p9 Candidate actual performance measurement

Status: new 10-Run measurement completed. This is not a re-score of p6/p8 and is not a 44-case performance claim.

## Environment

- Source commit: `6d6cf5a`
- Candidate image: `tempera-console:p9-6d6cf5a`
- Image ID: `sha256:af3c91ead221f42240f9c03e4e1b14c2e759ba6a6ef251d89e1b5adb9977e9d6`
- Model: DeepSeek `deepseek-flash` (existing approved profile)
- Target: existing OWASP BenchmarkJava v1.2 image, official sample and CWE aliases
- Run condition: read-only, 2 workers, 200,000 token budget, 25 steps, 300-second product timeout, shadow verification
- Response path: normal filtered observation path, `roe_rs_masking_mode=fast`; metadata-only p9 results were excluded

The 10-case sample was fixed before execution: 5 positive and 5 negative supported-scope cases:

```text
Positive: 00303, 00607, 00656, 00679, 00696
Negative: 00175, 00892, 01030, 01225, 01265
```

## Smoke Test

Smoke Run `abfaa7ff6423462db5a89fe3d8302a49` completed with DeepSeek `deepseek-flash`, 18,608 tokens, and Gateway evidence `verified`. The stored diagnostic response contained 1,511 bytes, proving this was not metadata-only. Two actions were filtered through the normal protected path and persisted. The existing sensitive-data filter tests also remained passing.

## New measurement

| Metric | p9 Candidate |
|---|---:|
| New Runs | 10 |
| TP / FP / TN / FN | 2 / 1 / 4 / 3 |
| Recall | 40.0% |
| Precision | 66.7% |
| FPR | 20.0% |
| F1 | 0.500 |
| OWASP sample score (Recall − FPR) | 20.0 |
| Tokens | 683,570 |
| Product run seconds | 1,186.2 |
| Harness wall seconds | 1,252.9 |
| Gateway manifests verified | 10 / 10 |
| Required API artifacts HTTP 200 | 10 / 10 |

The first Recall target (40%) was reached exactly. Precision 90% and FPR 5% targets were not reached.

## Result integrity and defect separation

- Findings, structured verification JSON, reports, usage, Gateway evidence, and orchestration artifacts were present for all 10 Runs.
- The negative case `BenchmarkTest01030` produced one official-CWE false positive (`CWE-22`); this is a model/assessment judgment result, not a storage or report-loss defect.
- `BenchmarkTest00656` ended `partial / agent_error` with `intent methodology_version is too long`. This is a confirmed product contract-handling defect that prevented that Run from completing; it is not evidence that the model judged the case negative.
- The remaining false negatives are recorded as model/coverage outcomes pending separate diagnosis; no safety or permission relaxation was made.
- No product code was changed during this measurement, so there is no before/after improvement claim.

## Artifact accounting

- New p9 Candidate artifacts: 10 Runs plus 1 Smoke Run under `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-actual*`.
- Reused historical artifacts for context only: p6/p8 and prior metadata-only p9 artifacts. They were not included in the new TP/FP/TN/FN totals.
- New Control Run: not executed. The existing `p9-control-rsoff` image is metadata-only and is not a valid detection Control. Therefore this is a Candidate measurement, not a new paired Control/Candidate comparison.

The 44-case expansion and independent Holdout remain unmeasured. This 10-case result must not be presented as full OWASP performance.
