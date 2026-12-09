# p8: final commit e8996e6, 44-case OWASP sample, same procedure as p6 (product results only)

Source e8996e6 (clean `git archive`, no other session's files). Image `tempera-console:p8-e8996e6` = `sha256:e28a231dd85d...` (image-id.txt);
853 source files hash-identical to the commit + `packaged-release.txt` from `RELEASE` (source-file-hashes.txt).
Same benchmark container, sample, driver (`run_cases.py`, unchanged), instruction, budgets (200k tokens, 25 steps, 300 s), model (DeepSeek), scoring (`analysis.py`, unchanged,
run in a copy with raw = raw-p8). 1 Run per case, serial. Baseline p6 (4eb4d26) is untouched. Settings/keys were copied to fresh `tempera-owasp-p8-*` volumes.
The only product-code difference between p6 and p8 is the planner argument tolerance (2c2d9c2) plus the report/verification-view fixes (411e3f5); docs/tests otherwise.

## Detection (measured, 1 Run per case)
| | p6 baseline | p8 | change |
|---|---|---|---|
| TP / FP / TN / FN | 5 / 1 / 21 / 17 | 3 / 5 / 17 / 19 | worse |
| Recall | 22.7% | **13.6%** | -9.1 pt |
| Precision | 83.3% | 37.5% | -45.8 pt |
| FPR | 4.5% | 22.7% | +18.2 pt |
| F1 | 0.357 | 0.200 | worse |
| OWASP score (TPR-FPR) | 18.2 | **-9.1** | worse |
| Independently verified (Gateway-verified only) | 0 | 0 | same |

Case transitions: TP->FN 3 (00679, 00724, 01433); FN->TP 1 (02710); TN->FP 4 (00175, 01315, 02376, 02384).
The new false positives are model readings of the safe variants (e.g. query text echoed back read as injection); 00679 was reported as CWE-209 instead of CWE-89.

**Not attributable.** One Run per case, LLM non-determinism was not measured, so this does not show that the change caused the drop or that it is noise. It also does not show an improvement.
The offline 27.3% re-score is not a detection result and is not used here.

## Cost / planner / termination (compare_p6_p8.py)
| | p6 | p8 |
|---|---|---|
| Rejected planner tool calls | 78 | 25 (the `purpose` classes: 62 -> 0) |
| Planner calls | 537 | 529 |
| Tokens total | 3,596,731 | 3,836,197 (+6.7%) |
| Tokens planner / verification | 3,379,985 / 216,746 | 3,594,352 / 241,845 |
| Run seconds / wall seconds | 1439 / 1748 | 1530 / 1808 |
| Failed model calls | 4 | 6 |
| goal_completed / no_executable_intent / partial_complete / token_budget_exhausted | 24 / 14 / 2 / 4 | 20 / 14 / 4 / 6 |

Token use did **not** fall: removing the rejected calls did not reduce total tokens in this run (more budget-exhausted Runs, more findings to verify).

## Finding states
| | p6 | p8 |
|---|---|---|
| Agent Reported findings | 11 | 14 |
| Runs auto-accepted (ai-auto) | 11 | 13 |
| Independently Verified | 0 | 0 |
| Verification records inconclusive (finding-verification, can exceed reported findings) | 12 | 16 |

Auto-acceptance is not human approval and not independent verification.

## Environment / validity
API or environment error cases: 0 of 44 (p6: 0). Gateway: all 44 manifests "verified" with 0 archive mismatches; all 44 `gateway-closure` integrity `ok`.
N/A (not measured): run-to-run variance, per-feature attribution, human review, cost in USD from the product (`cost_usd` null; list-price estimate $0.87 peak rate vs $0.79 p6).

## Regression / E2E
See p7-results/TEST-RUN.md (section p8).
