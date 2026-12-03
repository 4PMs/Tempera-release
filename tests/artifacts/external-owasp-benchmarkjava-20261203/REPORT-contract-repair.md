# Pipeline contract and evidence-integrity repair (after the stopped OWASP pilot)

Baseline kept: product f1ad073, image `tempera-console:p5-f1ad073` (`sha256:e7c4ee757ae8…`), 34 preserved Runs under `raw/`, the 44-case sample
(`sample.json`, sha256 028296f4…, 10 cases never executed), sealed Gateway exports in the Console volume `tempera-owasp-p5-console-data`
(read-only copies were taken to scratch; originals untouched), baseline scoring in `baseline/` (`results-final.baseline.json`, `analysis.baseline.py`).
No Benchmark Run was started in this step. This is a data-contract repair, not a detection-performance change.

## Defects (reproduced) and where they are

| # | Defect | Code | Effect in the 34 Runs |
|---|---|---|---|
| 1 | Claim parameter contract: the verifier reads `marker` / `status_code` / `signature`, the Planner tool left `claim_parameters` a free string map and checked keys only for `exposure_signature` | `verification/verifier.py` (`_evaluate_claim`) vs `agents/strategy/planner.py` (`report_finding` schema + `_finding_tool_calls`) | 9 of 11 findings carry an unreadable claim (`value`/`text`/`substring`/`signature`/`status`/empty); verdict stays `inconclusive` |
| 2 | In-run shadow finding record dropped `cwe_id`; post-run rebuilds the finding from that record | `agent/runner.py` `record_shadow` → `verification/post_run.py` `_prepared` | post-run verdict `cwe_id` = None for all 11 |
| 3 | Post-run declared every action as `GET` although the intent could be a `HEAD` | `verification/post_run.py` `_declared_actions` | 19 `method_mismatch` rows (declared GET, observed HEAD) |
| 4 | URL comparison was a raw string compare, so `'` vs `%27` (and `+` vs `%20`) differed | `evidence/gateway_correlation.py` `_normalize_url_for_comparison` | 3 of the 4 `url_mismatch` rows, including the request that produced the SQL error |
| 5 | Optional claim: 2 findings have no ClaimSpec (one is a "no weakness demonstrated" entry stored as a finding) | by design (claim is optional) | stays `inconclusive` (`finding has no ClaimSpec`); not changed |

Not a defect: the 4th `url_mismatch` is a real difference (Agent declared `Area=1&answer=2&Area=3`, the Gateway observed `Area=3&answer=2`). It stays a mismatch.

## Fix (reused contracts, no new engine)
- `verification/claims.py`: one table `CLAIM_PARAMETER` (+ `claim_parameter_errors`) — the verifier now reads its parameter names from it and the Planner validates `report_finding` with the same table, with the contract named in the tool description. A claim the verifier cannot read is refused with a field error when made. Shape only: a well-formed claim is still checked against the stored response, so a missing marker is `refuted`, and independence still needs the Gateway-sealed manifest.
- `agent/runner.py`: the in-run record now carries `cwe_id`. `verification/post_run.py`: reads it, and for Runs recorded earlier falls back to the CWE on that finding's own in-run verdict (no invention).
- `verification/post_run.py`: the declared method comes from the intent (`HEAD` or `GET`).
- `evidence/gateway_correlation.py`: path and query compared percent-decoded; path, parameter names, values, count and order still must agree.

## Finding vs Report (item 5): no code defect found
The report document seeds a Finding only when its weakness state is `confirmed` (`security/findings.py::run_weaknesses`):
Agent-reported = `candidate` until the Run *and* the CWE are accepted; any `partial` Run (10 of the 34, e.g. `no_executable_intent`, budget stop) is forced to `unmeasured`.
So 00696 (completed) was `candidate`, 00724/01616 (partial) were `unmeasured`. The Agent's `report.json`/`result.json` do contain the finding (checked for 00696).
This keeps "Agent reported", "operator/AI-review accepted", "independent evidence", "claim verified" as separate states, as required; nothing was changed.
Limit that remains: a document reader sees no line saying "N Agent findings are awaiting review"; the same data is in `derived.finding_verification`.

## Verification without a new Run
- `tests/test_pipeline_contracts.py` (33 tests): on the pre-fix sources (HEAD, exported to scratch) 10 fail (table absent, wrong-named claim stored, `cwe_id` KeyError, HEAD declared as GET, `'` ≠ `%27`, 0 of 3 preserved url rows normalise); on the fixed sources all 33 pass.
- Post-run re-run with the fixed code over the 34 preserved Run folders (scratch copies; `derived/post-run-fixed-rerun.json`):
  correlation 110 matched + 1 url_mismatch (was 88 + 19 method + 4 url); 11 findings, 10 with CWE retained (01956 never had one), 11/11 `independent_confirmed`/`matched`,
  11/11 `inconclusive`. They are **not** verified: their stored claims are malformed or absent. That is the correct outcome and is deliberately not "repaired" retroactively.
- Diagnostic only (`derived/claim-text-vs-stored-body.json`): of the 9 findings that stated a text, 8 appear in the stored body; 00696's quoted text does not (so a well-formed claim there would be refuted, not verified). A text that appears (e.g. 01862 `BenchmarkTest01862`, 01604 `status 500`) shows the claim is *readable*, not that it proves the stated weakness.

## Scoring (`analysis_v2.py`, `results-v2.json`; baseline untouched)
Reads the post-run record, keeps five levels apart (agent_raw → agent_asserted → console_accepted → independent_trace → claim_verified) and two correctness rules
(official CWE; any-CWE finding counted as a false positive on a negative case, never as a detection on a positive one). Unexecuted, unsupported-category, GET-only-untestable and
budget-stopped cases are reported beside, not inside, the headline.
Agent-raw / official CWE, 34 executed: TP5 FP2 TN13 FN14 (identical to baseline). Any-finding rule: FP5 (adds 01604 CWE-209, 01862 CWE-1004, 01956 "no weakness" entry).
Console-accepted: TP1 FP0 TN15 FN18. Independent trace: same as raw (all 11 matched). Claim-verified: 0.
Headline (executed, supported category, testable by GET, not budget-stopped; n=12): TP4 FP0 TN3 FN5 (official), FP1 under any-finding.

## Still limited after this repair
- Existing claims remain unverifiable; only future Runs benefit. Whether DeepSeek now supplies `marker` correctly is **untested** (no new Run).
- A readable marker does not prove the semantic claim (e.g. "cookie lacks HttpOnly").
- Header/cookie-only inputs cannot be sent (GET/HEAD tool); weakrand/hash/crypto have no response-observable surface.
- CWE is Agent-asserted; the sealed export proves the request/response, not the CWE.
- The 1 genuine declared-vs-observed difference (duplicate parameter) is unexplained: the Agent's request builder sent one value.
