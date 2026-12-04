# P0 OWASP 10-case performance evaluation

Status: completed from preserved real-run artifacts. This is a 10-case measurement, not a 44-case result.

## Fixed sample

The pre-fixed sample is unchanged and contains 8 real positives and 2 negatives:

```text
02430, 00679, 01433, 00083, 00372, 00175, 01616, 01832, 02098, 02653
```

The official OWASP sample labels, CWE aliases, independent scorer, target image, and DeepSeek profile were reused. Four cases are in the previously declared unsupported black-box GET categories and are reported, not removed.

## Smoke gate

The preserved p6 normal observation path has 31/31 stored responses with an observation blob, including status/path metadata and filtered body bytes. The response-filter safety and masking contract tests pass (`17 passed`). The metadata-only p9 run is excluded from this performance set.

No raw-response bypass was added. No safety boundary, scope, request limit, approval path, or MetadataOnlyFilter default was changed.

## Same-sample measurement

Control = p6 (`4eb4d26`); Candidate = p8 (`e8996e6`). Both are preserved real DeepSeek runs using the same 10 cases, OWASP target, model family, budget (200,000 tokens), step limit (25), timeout (300 seconds), read-only scope, and independent CWE scoring. p8's previously recorded product changes remain the Candidate condition; no new product fix was applied for this comparison.

| Metric | Control p6 | Candidate p8 |
|---|---:|---:|
| TP / FP / TN / FN | 3 / 0 / 2 / 5 | 1 / 1 / 1 / 7 |
| Recall | 37.5% | 12.5% |
| Precision | 100.0% | 50.0% |
| FPR | 0.0% | 50.0% |
| OWASP sample score (Recall − FPR) | 37.5 | -37.5 |
| Tokens | 777,555 | 577,068 |
| Agent run seconds | 275.4 | 252.4 |
| Harness wall seconds | 343.8 | 309.5 |

## Interpretation

The 10-case Control does not meet the first Recall target of 40%, although it exceeds the historical 22.7% 44-case p6 recall on this small sample. Candidate p8 regresses on this paired sample: Recall, Precision, and FPR are all worse. The 10-case result is directional only and is not a claim about full OWASP performance.

No new product defect was isolated from this comparison that can be safely fixed without changing the experimental condition. Therefore no product code, Goal Management, Agent count, architecture, safety policy, or request permission was changed.

The metadata-only p9 run remains separately preserved as `metadata_only_configuration` and is not included in TP/FP/TN/FN. Offline ROE-intervention analysis remains separate from this live DAST measurement.

## Next gate

Do not expand to all 44 cases or the independent holdout based on this Candidate result. A follow-up must first identify and minimally fix a reproducible product defect, then rerun this exact 10-case sample under the same conditions before any expansion.
