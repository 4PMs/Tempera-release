# Run p6 — source 4eb4d26, image tempera-console:p6-4eb4d26 (44 cases, 1 Run each)

Raw per-case records: `../raw-p6/` (+ `verification-gateway.json`, `verification-shadow.json`, `gateway-manifest.json` per case, copied from the Run's agent folder).
Run state incl. Gateway-sealed export, task DB, evidence blobs: `../state-p6/` (encrypted provider key files removed). Driver log: `../pilot-p6.log`.
Image = source: 854 files under packages/tempera-agent, packages/tempera-contracts, apps/gateway, apps/console hash-identical to the 4eb4d26 tree.
Unchanged: run_cases.py, analysis.py, analysis_v2.py, analysis_v3.py, sample, grader, protocol. The baseline files in the parent folder are untouched.
Analysis scripts read `raw/`; they were run in a copy of this folder with `raw` = `raw-p6` (`refresh.sh`), so baseline results-*.json were not overwritten.
`compare.json` is the corrected comparison (supersedes the interim transition tally, which mixed positives on negative cases into the TP sets).
Evidence limits: single Run per case; LLM non-determinism is not measured; post-run verification is formal (claim vs sealed response), not proof of the weakness.
