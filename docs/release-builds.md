# Release build record

Each row is an image built from a **clean `git worktree` of the named commit** (no uncommitted files), then exercised with
`tests/e2e/docker_e2e.py` (real Console, Gateway Controller, runner, ActionBoundary; **mock** planner and screener, no real LLM).

| Source commit | Image tag | Image id (digest of the local image config) | E2E result |
|---|---|---|---|
| `65b503c` | `tempera-console:release-65b503c` | `sha256:6a35631ec6e58ff799da7a013f37b2ab6a3343d71a519b07ab9b1384eb922435` | Console and Gateway Controller both healthy; Run completed on the first attempt, 5 intents, 2 Workers overlapping in the target's own log, 5 verification judgements (1 refused); scan of the image found no `.env`/key files and not the operator's real secret value |
| `935e0b1` | `tempera-console:release-935e0b1` | `sha256:0e5233a207e357f7ef4e5c57916eaea0cb59a4cbfd850dae31a4776d9fb76f4e` | 1st attempt: Run failed at the planner call (`ConnectionError`, mock service unreachable from the container); 2nd attempt: completed, 5 intents, 2 Workers overlapping in the target's own log, 5 verification judgements (1 refused), independent Gateway evidence sealed |
| `2b59bb7` | `tempera-console:20261202.1-steer` | `sha256:7dbe336780a38994e58fcfce335d2920a26eb886f0c1918eed40144022c65559` | Real DeepSeek Run driven through a real browser against this image with the operator password on (sign-in, steer, approve/reject, pause, resume, end, report; proof bundle valid); isolated installer rehearsal (new install, restart, same-version update, update from `20261129.13` with data kept). The mock-planner `docker_e2e.py` was not re-run. EXE `TemperaSetup-20261202.1-steer.exe` SHA-256 `19106046F2761DE0AA6FC93A13D95AB6EC43AC5067C6BE05F7BE81DB3CBAB1A3`. Details: `docs/release-20261202.1.md` |
| `874ea8d` | (removed) | `sha256:6c358c50c2cf…` | **Failed**: every Run returned HTTP 500 because the Gateway observer could not start (config named `gateway.tempera_gateway.*`). Fixed in `17cc61c` |

Notes: the image id is the local Docker image id; it is not a registry digest because the image was never pushed. The
first-attempt failure of `935e0b1` was not reproduced on the second attempt and its cause (host-to-container network from the
mock service on Windows) was not established.
