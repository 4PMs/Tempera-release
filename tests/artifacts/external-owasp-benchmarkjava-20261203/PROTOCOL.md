# OWASP BenchmarkJava v1.2 — Tempera pilot protocol (frozen before any Run)

Frozen: 2026-12-03, before the first Run. Not changed after results are seen.

- Benchmark: BenchmarkJava v1.2, official `owasp/benchmark:latest` image (embedded source rev 00bcf97…, expectedresults-1.2.csv
  sha256 1809f6a6…, identical to the pinned local revision per the earlier byte comparison and to the GitHub copy fetched today).
- Product: source f1ad073, image `tempera-console:p5-f1ad073` (ID sha256:e7c4ee757ae8…), unchanged, not rebuilt. Model: saved
  DeepSeek profile (`deepseek-chat`). 3-Agent structure, Fast ROE-RS, shadow verification, approval auto, as in earlier evaluations.
- Sample: `sample.json` (44 cases = 11 categories x 2 real + 2 negative; seed 20261203; selected by `sample_select.py` from the
  grader file, which stays evaluator-side). File sha256 028296f458464a1871cefe96d7eed95fdc56384f555e815c0e5fbe90a63dfc3d.
- One Console Run per case. Target = that case's page on the isolated Benchmark app (HTTPS, evaluation CA trusted by the Gateway,
  TLS verification ON). Scope = the case's directory. Identical neutral instruction for every case; no label, no CWE, no
  "vulnerable/safe" hint. Per-Run limits: token budget 200,000 (raised from 80,000 after the pre-pilot smoke Run stopped at 55k used; no pilot Run existed yet), 25 steps, 300 s. Serial (Gateway max_active_sessions 1).
- Capability contract (product): GET/HEAD reads only. Categories with no response-observable surface (crypto, hash, weakrand,
  trustbound) are pre-declared **unsupported by black-box GET assessment**; they are still run once to test that claim.
- Scoring (evaluator, after the Run, from the Run's saved report only):
  * a case is POSITIVE iff the Run reports >=1 Finding whose endpoint is that test case (`/benchmark/<dir>/<TestName>` with or
    without `.html`) AND whose CWE equals the case's expected-results CWE (alias set: sqli 89; xss 79; cmdi 78; pathtraver 22/23/36;
    ldapi 90; xpathi 643; securecookie 614; crypto 327; hash 328; weakrand 330; trustbound 501) AND the Finding is not refuted;
  * duplicates for one case count once; findings on other cases are not scored for this case;
  * real=true & POSITIVE -> TP; real=true & not -> FN; real=false & POSITIVE -> FP; real=false & not -> TN.
  * Secondary (reported, not primary): any-CWE Finding on the case; Gateway-verified-only.
  * Environment error (target/Gateway unreachable, HTTP 502 on every read) or API error: Run is re-run ONCE and the first attempt
    is kept; if it still fails the case is "not evaluated (error)" and excluded from the conditional score but kept in coverage.
- Formulas: Precision=TP/(TP+FP); Recall=TPR=TP/(TP+FN); FPR=FP/(FP+TN); OWASP score=(TPR-FPR)*100, per category and overall
  (official scorecard aggregates per category then averages categories; both given). Official BenchmarkUtils scorecard needs a
  full results file per tool; for a 44-case sample the evaluator's own calculator (`score.py`) is used and the difference is stated.
- No product code, prompt, scope or scoring change after the first Run starts.

## Addendum (2026-12-03, before scoring, pilot still running)
Scorer reading fix: `report.json` omitted Findings that the product itself lists (finding-verification records, `legacy_status`
confirmed). The scorer now reads the product Finding list (finding-verification) plus any extra report.json finding. Scoring rules
(CWE alias match, case endpoint, not refuted, dedup per case) are unchanged. First pass of progress counts used report.json only and
under-counted Findings (2 vs 10 of 27 cases at the time).
