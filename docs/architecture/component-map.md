# Component map

What each top-level path actually is on `98e93ef`. Classified from file contents, git state and
Docker COPY lines, not from folder names.

| Path | Tracked / untracked / ignored files | What it is | Used on the run path | In Docker build | Action |
|---|---|---|---|---|---|
| `console/` | 1457 / 0 / 69 | FastAPI Console backend (`backend/`), built frontend bundle (`frontend/`), contracts, scenarios, model catalog | Yes: `uvicorn console.backend.app:app` | Yes (`COPY console`) | Move to `apps/console` later |
| `apps/console/` | 212 / 0 / 2 | Built static web assets only (`web/`), no Python source | Served by `frontend_static.py` | No | Reconcile with `console/frontend` |
| `packages/tempera-agent/` | 240 / 0 / 114 | Agent library, src layout: `tempera`, `tempera_agent_cli`, `tempera_defense` | Yes | Yes | Keep; split internals later |
| `packages/contracts/` | 0 / 0 / 1 | Only a `__pycache__`. Not a package | No | No | Remove when empty cache is cleared (ignored) |
| `gateway/` | 37 / 0 / 30 | Gateway observer, evidence sealing, plugins | Yes (Console client, seal) | Yes | Keep |
| `gateway_controller/` | 19 / 0 / 10 | Independent Gateway Controller API and session store | Yes: Compose service | Yes | Keep as a separate process |
| `attacker/tempera_recon/` | 18 tracked | Recon package | Compose mounts `./attacker` read-only at `/input/agent` | No | Keep |
| `attacker/tempera_agent/` | 0 tracked source / 6 untracked / 606 ignored | **Residue of the old location**: `.venv`, `.env` with provider keys, egg-info, `__pycache__`, no `.py` source | Not as source | No | **Do not delete**; keys and venv are the owner's. Ignore in git |
| `services/console/` | 0 / 0 / 24 | Only stale `.pyc` of an older layout | No | No | Safe to remove (ignored cache) when owner agrees |
| `runtime/` | 0 / 0 / 1 | One stale `safe_orchestrator*.pyc` | No | No | Same |
| `input/`, `agent-runs/`, `research/` | empty | Runtime data roots. `input/` is git-ignored; Compose mounts `./agent-runs` | Data only | No | Keep out of source |
| `deployment/docker/` | tracked | `Dockerfile`, Compose files; also empty `agent-runs`, `attacker`, `gateway` mount placeholders | Yes | — | Keep |
| `deployment/tempera-gateway-controller/` | tracked | Controller config | Yes | Yes | Keep |
| `deployment/windows/` | tracked; `installers/` ignored (108 MB) | Windows launcher scripts; installer output | Release | No | Keep; outputs stay ignored |
| `scripts/` | 2 | `build-installer.ps1`, `dev.ps1` | Dev | No | Keep |
| `tests/` | 60 tracked, `e2e/` untracked, `artifacts/` ignored | Pytest suite | — | No | `tests/e2e` belongs to another session; do not move |
| `docs/` | 12 | Design and handoff documents | — | No | Keep; this audit adds `docs/architecture/` |
| `%SystemDrive%/` | 0 / 4 untracked | A literal folder holding `ProgramData/Microsoft/Windows/Caches/*.db` (976 KB), created 2026-12-01 17:37 | No | No | See below |

## `%SystemDrive%`

Created at 17:37 on 1 Dec, containing Windows cache databases. Nothing in the repository, scripts or
Compose references it. The folder name is the unexpanded Windows variable, so a tool run from this
directory wrote to `%SystemDrive%\ProgramData\...` without expanding it (typical when a program receives
a path through a shell that does not expand `%VAR%`). I could not identify which process did it, so the
cause is **probable, not confirmed**. It is 4 regenerable cache files; it is ignored from now on and not deleted.

## Docker build context

`.dockerignore` is an allow-list (`**` then `!console`, `!gateway`, `!gateway_controller`,
`!packages/tempera-agent`, `!deployment/tempera-gateway-controller`, `!RELEASE`). `attacker/` and
`attacker/tempera_agent/.env` are therefore **not** sent to the build. `console/` includes
`console/backend/data/kev.sqlite` (a data file) and the built frontend.

## Inside the Agent package

`src/tempera/` has 25 subpackages. Several already match the target responsibilities
(`orchestration`, `intents`, `storage`, `verification`, `evidence`, `scope`). Others do not:

- `agent/` (30 files, 6.6k lines) mixes runner, planner, provider, boundary, notifications, self-update, MCP server.
- `planner/` (21 files) is the older planner family; `agent/planner.py` is the one the runner uses.
- `state/`, `graph/`, `decision/`, `mission/`, `db/` overlap or are shims.
- `tempera_defense/` is the defensive-side application, packaged together with the Agent.
