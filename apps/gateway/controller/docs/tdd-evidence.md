# Strict TDD evidence

실제 실행에서 관측한 대표 vertical RED→GREEN 기록이다. 전체 terminal transcript 대신 재현 가능한 command와 핵심 failure/pass를 남긴다.

## Session create/idempotency

- RED: `uv run --extra test pytest -q tests/test_session_create.py::test_create_is_idempotent_and_conflicting_duplicate_is_rejected`
- Failure: `ModuleNotFoundError: No module named 'tempera_gateway_controller'`
- GREEN: `1 passed in 0.06s`

## dumpcap/cursor/redaction

- RED: `uv run --extra test pytest -q tests/test_capture_sources.py`
- Failure: `ModuleNotFoundError: No module named 'tempera_gateway_controller.capture'`
- GREEN with validation/security: `12 passed in 0.19s`

## Observer adapter/finalization/recovery/health

- RED: `uv run --extra test pytest -q tests/test_observer_adapter.py tests/test_service_lifecycle.py`
- Failure: `ModuleNotFoundError: No module named 'tempera_gateway_controller.observer'`
- GREEN: `7 passed in 0.34s`

## FastAPI loopback/config

- RED: `uv run --extra test pytest -q tests/test_config.py tests/test_api_e2e.py`
- Failure: missing `tempera_gateway_controller.config` and `.app`
- GREEN: `2 passed in 4.66s`

## Deployment artifacts

- RED: `uv run --extra test pytest -q tests/test_deploy_contract.py`
- Failure: three `FileNotFoundError` results for unit/config/install artifacts
- GREEN: `3 passed in 0.01s`

## Per-source finalize metadata

- RED: observer source absent from finalize `sources` map
- GREEN: targeted lifecycle + E2E `2 passed in 0.75s`

## Production hardening follow-up

- RED: pre-existing evidence directory left a non-durable startup failure; observer child pipes were not safely drained.
- GREEN: startup failure is persisted as `failed`, active-session capacity is released, observer stdout is drained, and stderr is discarded to avoid pipe deadlock or raw log credential persistence.

## Final suite

- `uv run pytest -q` → `27 passed`



