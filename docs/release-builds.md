# Release build record

Each row is an image built from a **clean `git worktree` of the named commit** (no uncommitted files), then exercised with
`tests/e2e/docker_e2e.py` (real Console, Gateway Controller, runner, ActionBoundary; **mock** planner and screener, no real LLM).

| Source commit | Image tag | Image id (digest of the local image config) | E2E result |
|---|---|---|---|
| `65b503c` | `tempera-console:release-65b503c` | `sha256:6a35631ec6e58ff799da7a013f37b2ab6a3343d71a519b07ab9b1384eb922435` | Console and Gateway Controller both healthy; Run completed on the first attempt, 5 intents, 2 Workers overlapping in the target's own log, 5 verification judgements (1 refused); scan of the image found no `.env`/key files and not the operator's real secret value |
| `935e0b1` | `tempera-console:release-935e0b1` | `sha256:0e5233a207e357f7ef4e5c57916eaea0cb59a4cbfd850dae31a4776d9fb76f4e` | 1st attempt: Run failed at the planner call (`ConnectionError`, mock service unreachable from the container); 2nd attempt: completed, 5 intents, 2 Workers overlapping in the target's own log, 5 verification judgements (1 refused), independent Gateway evidence sealed |
| `3a2cd3d` | `tempera-console:20261202.2-steer` | `sha256:94e9c3cef7fa2ca705e88c6e86065242a53b8c4b93978817dc05e2fe90fb2978` | Real DeepSeek Run driven through a real browser against this image (steer, approve/reject, pause, resume, end, report; proof bundle valid); isolated installer rehearsal (new install, same-version update, data kept). No Console login. The mock-planner `docker_e2e.py` was not re-run. EXE `TemperaSetup-20261202.2-steer.exe` SHA-256 `9AF88CA3C3541F82C2E553AEAFE68B458905C6D3583980ABFEA1A974214B414E`. Details: `docs/release-20261202.2.md`. `20261202.1-steer` carried a login and is superseded |
| `e3df4b9` (EXE: `567086e`) | `tempera-console:20261202.3-rc1` | `sha256:cce8c9cee833a62ec9b144c256080d692bc4396b3539223366344128e6ef6511` | **RC.** Mock-model container E2E: Run completed. Clean-worktree regression 626 passed / 9 skipped / 0 failed (at `e3df4b9` and at `567086e`). Installer rehearsal (isolated project) from `20261129.13-model-catalog`: updated, data kept, start/stop/diagnose, operator session, registered-address discovery. EXE SHA-256 `3179C898269D9BA44D409E3382F336B0BB4A4813EEF2F603B39A1FDC04861144`. Not done: clean Windows PC, real-model Run (see `release-20261202.3.md`). |
| `874ea8d` | (removed) | `sha256:6c358c50c2cf…` | **Failed**: every Run returned HTTP 500 because the Gateway observer could not start (config named `gateway.tempera_gateway.*`). Fixed in `17cc61c` |

Notes: the image id is the local Docker image id; it is not a registry digest because the image was never pushed. The
first-attempt failure of `935e0b1` was not reproduced on the second attempt and its cause (host-to-container network from the
mock service on Windows) was not established.
