# OWASP BenchmarkJava v1.2 — Tempera pilot, STOPPED (partial, interim; not a baseline)

Stopped by operator after 34 of 44 frozen cases. 10 cases NOT EXECUTED (never started): 00321 trustbound+, 01748 pathtraver-, 02413 cmdi-,
01845 hash+, 00892 xss-, 01224 xpathi+, 00466 hash-, 01315 sqli-, 00010 weakrand-, 01265 xss-. Case 02037 was in flight at the stop and was
allowed to finish (harvested after stop). Product f1ad073 / image p5-f1ad073 (e7c4ee757ae8), served model deepseek-flash (requested deepseek-chat).
Raw: raw/<case>/ (case, report, usage, finding-verification, verification-gateway, verification-shadow, gateway-events/evidence, summary).
Computation: analysis.py -> results-final.json. Nothing here is the OWASP full-benchmark score.

## Counts (34 executed, 0 environment/API errors)
raw = confirmed (agent self-asserted, 11/11) : TP5 FP2 TN13 FN14; P .71 R .26 FPR .13 F1 .38; micro score 13.0; macro 10.0 over 10 cats (xss undefined: its 3 negatives were not executed).
independently verified: TP0 FP0 TN15 FN19 (0 of 11 findings reached verdict "verified").
supported cats (22 cases): TP4 FP0 TN9 FN9 (R .31, score 30.8). pre-declared-unsupported cats (12): TP1 FP2 TN4 FN5.
Termination: no_executable_intent 15, goal_completed 8, token_budget_exhausted 8, partial_complete 3.
Cost (34 runs): 3,313,066 tokens (prompt 3,077,887 incl. 1,720,320 cache-read; completion 235,179); 681 model calls (strategy 495, verification 186, 10 failed);
Run time 1,411 s (harness wall 1,589 s); est. USD 0.70 at peak list price / 0.35 off-peak (product reports cost_usd=null).
Host disk free 22G -> 14G (benchmark image + 3 volumes/containers); nothing deleted.
