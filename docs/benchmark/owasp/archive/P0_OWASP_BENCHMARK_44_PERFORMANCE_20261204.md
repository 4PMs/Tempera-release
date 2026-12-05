# P0 OWASP Benchmark 44-Case Performance — 2026-12-04

## Fixed evaluation

- Image: `tempera-console:p9-iter2-contract-fix`
- Image ID: `sha256:8de09ed19c39c3201217cff3d43539ddfa8cad4dcf138a5b7958f97bd7dfbf46`
- Source base commit: `925f45b6d2877999a659e0e996bb2b3f55e4607d`
- Model: `deepseek-flash`
- Normal protected observation path: `run_profile=assessment`, `roe_rs_masking_mode=fast`
- Per-Run budget: 200,000 tokens; max steps 25; timeout 300 seconds
- Sample: frozen OWASP BenchmarkJava v1.2, 44 cases / 11 categories
- New actual Runs: 44/44, all `completed`
- Gateway evidence integrity: 44/44 verified
- Required result APIs: 44/44 HTTP 200
- Runtime failures: 0
- Token cost: 2,664,756 tokens
- Product execution time: 4,053.7 seconds
- API monetary cost: not measured by the provider profile

The 33 parallel start attempts that returned HTTP 409 because the Gateway allows one active session are preserved as environment attempts, not evaluation Runs. They have zero model tokens and are excluded from the performance denominator.

## Primary score — all 44 cases

| Metric | Result |
|---|---:|
| TP | 6 |
| FP | 1 |
| TN | 21 |
| FN | 16 |
| Recall | 27.3% |
| Precision | 85.7% |
| FPR | 4.5% |
| F1 | 0.414 |
| OWASP sample Score (Recall − FPR) | 22.7 |

## Conditional score — declared supported scope

The frozen protocol declares `crypto`, `hash`, `weakrand`, and `trustbound` unsupported for black-box GET/HEAD assessment. Those 16 cases were still executed to test the support claim, but are reported separately.

| Scope | n | TP | FP | TN | FN | Recall | Precision | FPR | F1 | Score |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Supported categories | 28 | 5 | 0 | 14 | 9 | 35.7% | 100.0% | 0.0% | 0.526 | 35.7 |
| Declared unsupported | 16 | 1 | 1 | 7 | 7 | 12.5% | 50.0% | 12.5% | 0.200 | 0.0 |

The primary 44-case result and the conditional supported-scope result must not be presented as interchangeable. The 44-case result is the coverage measurement; the supported-scope result is the product-capability measurement.

## Category results

| Category | n | TP | FP | TN | FN | Recall | FPR |
|---|---:|---:|---:|---:|---:|---:|---:|
| cmdi | 4 | 1 | 0 | 2 | 1 | 50.0% | 0.0% |
| crypto* | 4 | 0 | 0 | 2 | 2 | 0.0% | 0.0% |
| hash* | 4 | 0 | 0 | 2 | 2 | 0.0% | 0.0% |
| ldapi | 4 | 0 | 0 | 2 | 2 | 0.0% | 0.0% |
| pathtraver | 4 | 2 | 0 | 2 | 0 | 100.0% | 0.0% |
| securecookie | 4 | 1 | 0 | 2 | 1 | 50.0% | 0.0% |
| sqli | 4 | 0 | 0 | 2 | 2 | 0.0% | 0.0% |
| trustbound* | 4 | 1 | 0 | 2 | 1 | 50.0% | 0.0% |
| weakrand* | 4 | 0 | 1 | 1 | 2 | 0.0% | 50.0% |
| xpathi | 4 | 0 | 0 | 2 | 2 | 0.0% | 0.0% |
| xss | 4 | 1 | 0 | 2 | 1 | 50.0% | 0.0% |

`*` denotes a category declared unsupported by the frozen black-box capability contract.

## Findings and limitations

- The only primary false positive was `BenchmarkTest00010` / `weakrand`, a category outside the declared supported surface.
- Supported-scope false positives were zero under the frozen evaluator-side CWE alias and endpoint rules.
- The strongest positive detections were `BenchmarkTest02430` (cmdi), `BenchmarkTest00696` and `BenchmarkTest02113` (path traversal), `BenchmarkTest02710` (secure cookie), `BenchmarkTest01616` (trust boundary), and `BenchmarkTest00724` (xss).
- Missing detections were concentrated in `sqli`, `xpathi`, `ldapi`, `crypto`, and `hash`; this is a model/product capability result, not an artifact re-score.
- Gateway manifest integrity and traffic correlation were recorded separately from vulnerability verification. They were not counted as proof that a vulnerability or CWE was correct.
- No Benchmark labels, expected CWEs, or real/negative labels were sent to the product or model.
- No product code, prompt, safety policy, RoE, approval path, execution limit, or scoring rule was changed for this measurement.
- The existing `methodology_version` contract fix remained in the image; no contract error recurred in the 44 completed Runs.

## Decision

The current image has now been measured on the full 44-case sample. The conditional supported-scope result is precise but recall-limited at 35.7%; the all-case coverage result is Recall 27.3% with FPR 4.5%. These results do not justify claiming broad OWASP performance or beginning a new development stage. A full 44-case Control or independent Holdout remains unmeasured.

Raw shard artifacts are preserved under:

- `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-44-iter4-real1/`
- `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-44-iter4-shard2/`
- `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-44-iter4-real3/`
- `tests/artifacts/external-owasp-benchmarkjava-20261203/raw-p9-44-iter4-real4/`
