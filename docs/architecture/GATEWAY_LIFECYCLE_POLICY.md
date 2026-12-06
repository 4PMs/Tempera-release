# Gateway lifecycle: closing a Run's independent evidence

Status: policy and tested building blocks. **Wiring into `LocalOrchestrator` is left to the owner of the in-progress Gateway Controller
work** (`local_orchestrator.py`, `local_gateway.py`, Dockerfile, compose are modified in the working tree by someone else and were not
touched). The proposed hook is at the end.

## Who does what

| Step | Owner | Where |
|---|---|---|
| Run id (32 hex) chosen at Run creation | Console (`LocalOrchestrator`) | the same id names the Gateway session **and** the Agent run directory (`config.run_id`) |
| Start observer session, get gateway URL + control token | Gateway Controller (separate service) | `GatewayControllerClient.start` |
| Agent sends its requests through the Gateway with action-id + control headers | Agent | `agent/gateway_link.py` |
| Finalize the session | Gateway Controller | `GatewayControllerClient.finalize` |
| Seal (manifest, hashes, independence statement) | Gateway side code, run by the Console | `apps/gateway/observer/tempera_gateway/seal.py` |
| Closure policy, idempotence, exact states, integrity check | this change | `apps/console/backend/runs/gateway_closure.py` |
| Re-verify the same Run against the sealed export | Agent post-run step | `verification/post_run.py` |
| Show it | Console | `/api/runs/{id}/finding-verification` (`post_run`, `closure`) and the report |

## Policy by how the Run ended

Every ending seals and verifies what the Gateway recorded: what happened before a failure or a stop is still evidence. What changes is
the promise.

| Ending | Seal | Verify | `evidence_scope` |
|---|---|---|---|
| completed | yes | yes | `complete_to_end` |
| step_limit | yes | yes | `complete_to_end` (the Run ran to its limit) |
| waiting | yes | yes | `complete_to_end` (the planner ran out of proposals) |
| failed | yes | yes | `partial_run_ended_early` |
| timeout | yes | yes | `partial_run_ended_early` |
| stopped (operator) | yes | yes | `partial_run_ended_early` |

No ending says a goal was reached.

## Exact states (never rounded up)

`gateway-closure.json` in the Run archive records, stage by stage: `session` (`finalized` / `finalize_failed`), `seal` (`sealed` /
`already_sealed` / `failed`), `integrity` (`ok` / `manifest_mismatch` / `source_mismatch` / `export_rebuild_mismatch` / ...),
`verification` (`verified_against_gateway` / `failed` / `invalidated` / `not_attempted` with a `reason`: `seal_failed`,
`run_id_mismatch`, `no_shadow_results`, `agent_run_not_found`, `export_integrity_*`).

- A failed stage is never replaced by weaker evidence. Agent-only evidence stays `agent_only`; there is no fallback that claims independence.
- A retry resumes at the stage that failed. A sealed export is never rewritten; a stored verdict is not recomputed.
- Two closers cannot both write (lock file); a stale lock is taken over after 120 s.

## Tamper evidence

The Agent runs as the same OS user as the Console, so a file inside the Run archive can be edited by it. The defence is not file
permissions but comparison with something it cannot write:

1. the manifest's own SHA-256 and size of `events.jsonl` (an edit to the events);
2. the Gateway's original evidence, which lives in the Gateway's trust domain and is mounted read-only into the Console: the export is
   rebuilt from it and compared byte for byte (an edit that also rewrote the manifest). This needs `source_dir` to be passed.

If the export changes after it was verified against, the stored verdict becomes `invalidated`.

What is **not** protected: if the Gateway's own evidence volume is writable by the Agent process, nothing here can tell. The compose
file must mount it read-only into the Console container. That is a deployment property, checked outside this module.

## Checked against the real Gateway observer (`tests/gateway/test_gateway_headers.py`)

- The control token authorises the Gateway and is **not** forwarded to the target.
- A request without the token, or with a wrong one, never reaches the target (401).
- The token is not written into any evidence file.

## Two gaps in the in-progress wiring (for its owner)

1. **Run id.** `_ensure_gateway_session` starts the session with the Console's `run_id`, but `_build_config` does not set
   `config["run_id"]`, so the Agent names its run directory with a random id. The verifier only trusts a manifest for the Agent's own run
   id, so verification will report `run_id_mismatch`. One line fixes it: `config["run_id"] = root.name` in `_build_config`.
2. **Verification call.** `_finish` seals but does not call the post-run step. Proposed replacement for the sealing block:

```python
from console.backend.runs import gateway_closure
...
state = gateway_closure.close_run_evidence(
    root, run_id, final_status, termination_reason=reason,
    finalize=lambda: client.finalize(run_id),
    seal=lambda destination: client.seal_into(run_id, destination),
    source_dir=client.evidence_root / run_id)
```
