# Tempera — Effective Configuration Consistency

Date: 2026-12-05 (KST)

## Change scope

The Console-to-Runtime ROE-RS contract was corrected without adding Agents, changing Finding View or Dedup logic, expanding authority, or relaxing safety limits.

### Requested and effective modes

- `fast`, `full`, and `benchmark` now persist an enabled `roe_rs` configuration with the requested `masking_mode`.
- `disabled` no longer creates a passthrough path. With no configured filter, Runtime falls back to `MetadataOnlyFilter`.
- Console-created Runs no longer discard `roe_rs_model`, `roe_rs_base_url`, `roe_rs_masking_mode`, or approval metadata.
- Benchmark mode no longer unconditionally overrides an explicitly configured protected filter.
- Capability-only write behavior remains unchanged.

Each Run configuration now records:

- requested/effective ROE-RS mode and filter state;
- model and provider;
- token budget, step limit, and time limit;
- verification mode.

The contract validator rejects mismatches before the Run is launched.

## Regression validation

Using harmless inputs and existing test doubles:

- ROE-RS/configuration tests: **66 passed**;
- broader related configuration and finding-state tests: **58 passed, 5 skipped**, 2 subtests passed;
- `git diff --check`: passed;
- no model calls, Benchmark reruns, Holdout runs, or new images were performed.

Validated cases include:

- `fast` binds the protected fast filter and does not construct a screener model client;
- requested/effective contract mismatch raises a clear `ValueError`;
- `disabled` resolves to metadata-only filtering;
- requested mode, effective mode, filter type, model, provider, and resource limits are persisted;
- missing filter configuration fails closed rather than releasing the response body;
- existing Finding View and Planner Dedup changes remain separate.

## Evaluation status

The prior 28-case artifacts remain unchanged. The earlier runtime regression report is preserved at [P0_RUNTIME_REGRESSION_20261205.md](P0_RUNTIME_REGRESSION_20261205.md).

This configuration fix has not yet received a new model-backed performance measurement. Recovery of Recall, token usage, execution time, or Partial count is therefore **not claimed**.

Before any future evaluation, the stored configuration must show matching requested/effective values and the actual filter state must be verified from the Run artifact.
