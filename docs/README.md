# Tempera Docs Index

Docs are grouped by topic. Each subfolder is flat; nothing here is more than
two levels deep.

- [`guides/`](guides/) — user/operator/integration docs: `quick-start`,
  `user-guide`, `user-manual`, `operator-control`, `steer-20261202`,
  `INTEGRATION_HANDOFF`, `frontend-integration-spec`, `frontend-change-matrix`,
  `long-run-stability` (soak 검증).
- [`architecture/`](architecture/) — system design and runtime contracts:
  `agents`, `capability-audit`, `capability-matrix`, `component-map`,
  `execution-flow`, `implementation-matrix`, `roe-effective-contract`,
  `roe-rs-masking-modes`, plus `EXECUTION_PLANE`, `MODULE_MAP`,
  `GATEWAY_CORRELATION_CONTRACT`, `GATEWAY_LIFECYCLE_POLICY`,
  `IMPACT_AWARE_ROE_HANDOFF`, `SAFE_EXECUTION`, `TOKENOMICS_PRICING`.
- [`phases/`](phases/) — the Phase 1–4 development specs: Goal Management,
  Goal Completion, Assessment Runtime, Capability Contract.
- [`console/`](console/) — Console UI integration history. Read
  [`CONSOLE_PHASE3_INTEGRATION_LOG.md`](console/CONSOLE_PHASE3_INTEGRATION_LOG.md)
  first — it compresses the 4 Phase-3 docs (build → data-gap finding →
  rollback → final QA) into one; originals in
  [`archive/`](console/archive/).
- [`evaluation/`](evaluation/) — internal evaluation runs and baselines. Read
  [`EVALUATION_20261202_LOG.md`](evaluation/EVALUATION_20261202_LOG.md) first
  — it compresses the 3 run-log docs (1st eval → fixes/2nd eval → external
  benchmark selection) into one; originals in
  [`archive/`](evaluation/archive/). `EVALUATION_EXPERIMENT_CONDITIONS` and
  `COMPARISON_BASELINES` are separate reference/spec docs, not logs.
- [`benchmark/owasp/`](benchmark/owasp/) — the OWASP BenchmarkJava P0
  investigation. Read
  [`OWASP_P0_INVESTIGATION_LOG.md`](benchmark/owasp/OWASP_P0_INVESTIGATION_LOG.md)
  first — it's the single chronological summary of all 11 iteration docs,
  which are preserved verbatim in [`archive/`](benchmark/owasp/archive/) for
  exact wording/tables.
- [`oss-research/`](oss-research/) — external OSS target candidate survey and
  validation (paperless-ngx).
- [`release/`](release/) — release notes, build docs, Docker quickstart,
  Windows clean-PC test, repository structure migration. Read
  [`RELEASE_HISTORY.md`](release/RELEASE_HISTORY.md) for the `20261202.x`
  build chain; `release-20261202.4.md` is the current/live release report,
  `.2`/`.3` are archived as superseded.

## Current P0 status (as of 2026-12-05)

Development baseline for the OWASP supported-scope (28-case) sample:
**TP=6, FP=0, TN=14, FN=8** (Iteration 6, see the investigation log). No full
44-case or independent Holdout re-measurement has superseded this baseline.
