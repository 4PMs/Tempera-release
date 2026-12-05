# Tempera repository structure migration map

Status: inventory and first migration boundary

Snapshot: `6dbe158` (inventory); structural commits: `19f945b`, `626eb71`, `0955d03`, `2523fbe`, `2f04652`

This document records the current implementation paths before moving source
files. It is intentionally based on imports, Docker COPY instructions, and
runtime calls; directory names alone are not treated as ownership evidence.

## Applied layout (apps/ restructure)

The Console and Gateway now live under `apps/`. Import namespaces are unchanged except where noted.

| Before | After | Import / run change |
| --- | --- | --- |
| `console/**` | `apps/console/{backend,frontend,contracts,scenarios,...}` | none: `console.*` resolves with `apps/` on `PYTHONPATH` |
| `gateway/tempera_gateway`, `gateway/observer_plugins` | `apps/gateway/observer/` | none: `tempera_gateway`, `observer_plugins` resolve with `apps/gateway/observer` on `PYTHONPATH` |
| `gateway/service.py`, `defense_history.py`, `defense_worker.py` (package `gateway`) | `apps/gateway/observer/tempera_gateway/` | `gateway.service` -> `tempera_gateway.service`; worker runs as `-m tempera_gateway.defense_worker` |
| `gateway_controller/**` | `apps/gateway/controller/` | `gateway_controller.tempera_gateway_controller.main` -> `tempera_gateway_controller.main` |
| `deployment/tempera-gateway-controller/config` | `deployment/config` | Compose/Dockerfile/yaml paths updated |

Image `PYTHONPATH`: `/opt/tempera/apps:/opt/tempera/apps/gateway/observer:/opt/tempera/apps/gateway/controller:/opt/tempera/packages/tempera-agent/src`.
Tests get the same roots from `tests/conftest.py`.

Root `attacker/`, `gateway/`, `agent-runs/` and `input/` remain only as runtime data folders (Compose bind-mount defaults and the Windows installer's
`PrepareExports`); they hold no source and stay ignored. `attacker/tempera_recon` is not moved yet (see below).

Not done: `packages/tempera-recon` (the Console runs it from the `/input/agent` export mount, so moving it changes the mount contract),
per-app Dockerfiles (Console and Gateway Controller share one image/tar in the installer), `apps/gateway/storage`
(no separate storage code exists). Removed: `apps/console/web` (unreferenced stray chunks). Moved: the defense replay contract to `packages/tempera-contracts` (`tempera_contracts.defense_replay`); `console.contracts.defense_replay` re-exports it.

## Final structure decisions

- **Dockerfile**: one `deployment/docker/Dockerfile`, one image and one installer tar shared by Console and Gateway Controller. The two
  services stay separate Compose services with their own volumes and users; the Controller alone writes Gateway evidence and the Console
  mounts it read-only. Not split per app.
- **Recon**: `attacker/tempera_recon` is tracked source that the Console runs *from the `/input/agent` mount*
  (`apps/console/backend/app.py` checks `/input/agent/tempera_recon/__main__.py` and puts `/input/agent` on `PYTHONPATH`). The same host folder also
  holds run exports, so source and data share one mount by contract. It is not moved: moving it would change what a customer's existing
  `attacker/` folder must contain. The Windows installer does not ship it, and the image does not contain it.
- **Runtime data**: root `attacker/`, `gateway/`, `agent-runs/` and `input/` are run data (ignored by Git, bind-mounted read-only). Compose already
  let each be overridden (`TEMPERA_AGENT_EXPORTS`, `TEMPERA_AGENT_RUNS`, `TEMPERA_GATEWAY_EXPORTS`). `TEMPERA_DATA_DIR` is now a single optional root
  for all three; unset, the resolved paths are byte-for-byte what they were. Container paths are unchanged. **No data is moved, copied, backed up or
  migrated**; changing where an existing install keeps its data would need detection, backup and recovery checks that were not built.
- **`apps/console/web`**: 212 tracked chunk files removed in `5cafe3c`. Nothing serves, copies or lists them: the Console serves `apps/console/frontend`
  (`frontend_static.py`), the Dockerfile copies `apps/console`, `index.html` and `frontend.sha256` name only `frontend/`, the installer takes the
  built image tar, and there is no build script that writes there. They are recoverable from Git history.
- **Contracts**: `apps/console/contracts/models.py` is Console-only and stays. The one contract Console and Gateway share
  (`defense_replay`) already lives in `packages/tempera-contracts`; Gateway no longer imports anything from `console`.
- **Not created**: `apps/gateway/storage` (no storage code exists), `packages/tempera-recon`, per-app Dockerfiles, any new service.
- **`%SystemDrive%` folders**: an empty-looking folder named `%SystemDrive%` holding Windows cache files appears in the working directory of some
  test run (seen at the repository root and under `apps/gateway/observer`). It is ignored by Git. Its creator was **not identified**: starting Python,
  a subprocess and the gateway tests individually did not reproduce it.

## Current implementation map

| Current path | Actual responsibility | Runtime evidence | Target location | Compatibility rule |
| --- | --- | --- | --- | --- |
| `console/backend/app.py` and `console/backend/**` | Console HTTP app, local run lifecycle, persistence, reporting | `deployment/docker/Dockerfile` copies `console`; Compose starts `console.backend.app:app` | `apps/console/src/console` | Keep `console.*` imports during the move; add a launcher/package shim before changing imports |
| `packages/tempera-agent/src/tempera/**` | Core Agent library: planner, worker, ActionBoundary, TaskStore, evidence, verification, runtime | `packages/tempera-agent/pyproject.toml`; Docker sets `PYTHONPATH=/opt/tempera/packages/tempera-agent/src` | `packages/tempera-agent/src/tempera/**` | Import namespace `tempera` is preserved |
| `packages/tempera-agent/src/tempera/orchestration/coordinator.py` | Intent planning/claim/parallel Worker coordination | `tempera.agent.runner` imports the compatibility path; CLI and defense agent use the same module | `packages/tempera-agent/src/tempera/orchestration/coordinator.py` | `tempera.agent.coordination` remains a re-export shim |
| `packages/tempera-agent/src/tempera/intents/tracker.py` | Intent contract validation and dependency-cycle checks | `tempera.mission` exports through the compatibility path | `packages/tempera-agent/src/tempera/intents/tracker.py` | `tempera.mission.intent_tracker` remains a shim |
| `packages/tempera-agent/src/tempera/storage/task_store.py` | Durable TaskStore, intent state, action/evidence relations | Imported through `tempera.db.tasks` by existing callers | `packages/tempera-agent/src/tempera/storage/task_store.py` | `tempera.db.tasks` remains a shim; SQLite paths are unchanged |
| `packages/tempera-agent/src/tempera/agent/action_boundary.py` | Actual execution boundary and ActionScope adapter | `runner.py` and `worker_dispatch.py` construct it; it calls existing ScopeGuard/impact policy | `packages/tempera-agent/src/tempera/execution/action_boundary.py` | Do not duplicate PolicyGate/ScopeGuard; retain old import during migration |
| `packages/tempera-agent/src/tempera/agent/tools.py`, `tools/**`, `executor/**`, `router/**` | Tool contracts, dispatch, transport and execution routing | Worker dispatch and runner imports | `packages/tempera-agent/src/tempera/execution/**` | Move after the ActionBoundary boundary is stable |
| `packages/tempera-agent/src/tempera/agent/methodology.py`, `skills/**` | Methodology and bundled skill context | Runner builds Worker context from these modules | `packages/tempera-agent/src/tempera/methodology/**` | Preserve bundled skill paths and package data |
| `packages/tempera-agent/src/tempera/verification/**`, `evidence/**` | Finding Verification, Intent completion evidence, EvidenceStore/Reader | Runner and post-run verification import these directly | `packages/tempera-agent/src/tempera/verification/**`, `evidence/**` | Already matches target ownership; relocate only with package-data tests |
| `packages/tempera-agent/src/tempera/scope/**`, `restraint/**`, `roe_rs/**` | Scope, Impact-aware RoE, Safe Proof and response filtering | ActionBoundary and runtime policy paths | `packages/tempera-agent/src/tempera/scope/**`, `roe/**`, `runtime/**` | Reuse existing modules; no second policy engine |
| `packages/tempera-agent/src/tempera/agent/provider.py`, `roe_rs/core/model_client.py` | Provider/model adapters and usage accounting | Runner and planner provider construction | `packages/tempera-agent/src/tempera/providers/**`, `tokenomics/**` | Keep provider behavior and UsageLog contracts unchanged |
| `packages/tempera-agent/src/tempera_defense/**` and `tempera_agent_cli/**` | Executable CLI/defense applications around the Agent package | `pyproject.toml` console scripts and CLI imports | `apps/attacker/**` | Keep command names `tempera` and `tempera-agent`; package core stays in `packages/tempera-agent` |
| `gateway/tempera_gateway/**` | Gateway observer, evidence sealing and observer plugins | Gateway image/package and Console Gateway client use it | `apps/gateway/**` | Preserve `tempera_gateway` namespace and evidence envelope format |
| `gateway_controller/tempera_gateway_controller/**` | Independent Gateway Controller API and session store | Compose runs `gateway_controller.tempera_gateway_controller.main` | `apps/gateway-controller/**` | Keep as a separate executable; do not merge it into Console or Agent |
| `console/contracts/defense_replay.py` | Contract imported by both Console and Gateway service | `gateway/service.py` imports `console.contracts.defense_replay` | `packages/tempera-contracts/src/tempera_contracts/defense_replay.py` | Move only this genuinely shared contract first; retain a Console compatibility re-export |
| `agent-runs/`, `input/`, Gateway evidence and SQLite files | Runtime data, not source | Console loader and Compose volumes read/write these paths | Named volumes / configured state roots | Never move into Python packages or commit generated records |

## Execution path confirmed

1. Console imports `LocalOrchestrator` from `console.backend.runs.local_orchestrator`.
2. `LocalOrchestrator` builds the Agent runtime configuration and starts the local Agent path unless the explicit Coordinator mode is selected.
3. `tempera.agent.runner` creates `TaskStore`, `ActionBoundary`, `EvidenceStore`, planner/provider adapters, and `TaskCoordinator`.
4. `TaskCoordinator` claims Intent nodes from the existing SQLite TaskStore and executes Worker calls in parallel slots.
5. Action execution remains behind ActionBoundary, which reuses ScopeGuard, impact policy, HITL and response filtering.
6. Gateway Controller is a separate Compose process. Console starts/finalizes sessions through `GatewayControllerClient` and reads sealed evidence through the existing read-only path.
7. Console imports finalized Agent/Gateway artifacts from configured input and state roots; those roots are deployment data paths, not package locations.

## Dependency and packaging findings

- There is no root `pyproject.toml` or root Python lockfile. The Agent package now owns `packages/tempera-agent/pyproject.toml` and `uv.lock`.
- Console owns a standalone `console/requirements.txt`; Gateway Controller has no separate requirements file and is installed from the shared Docker image requirements.
- The only Node lockfile is inside the API-recon skill script. The checked-in Console frontend is a built static bundle, so a Node workspace cannot be inferred from it.
- Docker builds one shared image from the repository root and copies `console`, `gateway`, `gateway_controller`, and `packages/tempera-agent`; its image `PYTHONPATH` points to the src layout.
- `packages/`, `runtime/`, and `services/` currently contain ignored cache artifacts but no tracked implementation source. They are reserved target locations, not current owners.

## Migration order

1. Keep this inventory and the existing test baseline as the rollback point.
2. Move the orchestration implementation into `tempera.orchestration` with an old-import shim; run the focused orchestration and full regression tests. **Done: `19f945b`.**
3. Move Intent contracts/tracking into `tempera.intents` with a shim. **Done: `626eb71`.**
4. Move TaskStore into `tempera.storage` with a shim; verify SQLite schema, generated run paths and teardown. **Done: `0955d03`.**
5. Add the `packages/tempera-agent` src-layout packaging boundary and update Docker/CLI installation without changing the `tempera` namespace. **Done: `2523fbe`, `2f04652`.**
6. Move the genuinely shared defense replay contract into `packages/tempera-contracts` only after both consumers use the compatibility export.
7. Add `apps/console`, `apps/attacker`, `apps/gateway`, and `apps/gateway-controller` executable wrappers; do not duplicate service logic.
8. Validate Docker, Windows installer, Intent parallelism, evidence/verification, and report generation.
9. Remove compatibility shims and unused legacy paths only in a separately authorized cleanup commit after all consumers are migrated.

## Non-goals for the first structural commit

- No new service, agent, database, policy engine, or verification contract.
- No Proxmox deployment work.
- No change to Finding Verification Enforced/Shadow behavior.
- No deletion of `%SystemDrive%/`; its origin is still unverified and the path is outside the current source migration.
