# Coordinator execution mode

The product image is the Console frontend and API. Set `TEMPERA_COORDINATOR_URL`
in the compose environment to enable real Runs.

`POST /api/runs/batch` forwards the validated Run request and one idempotency
key to the Coordinator. The Coordinator owns the lifecycle:

```text
Console -> Coordinator -> Gateway observer session
                    -> Target lifecycle
                    -> Attacker Controller -> Agent Runtime
```

The Console exposes the Coordinator lifecycle through the same UI API:

- `GET /api/runs/batch/{job_id}` polls job and Run state.
- `POST /api/runs/batch/{job_id}/stop` requests a safe stop.
- `GET /api/runs/{run_id}/logs` reads bounded lifecycle records.
- `GET /api/runs/{run_id}/stream` proxies the Coordinator SSE stream for status,
  lifecycle logs, Agent events and terminal state.
- `GET /api/runs/{run_id}/agent-events` reads the live/archived Agent event set.
- `GET /api/runs/{run_id}/browser-events`, `/album`, and `/raw-album` expose the
  Agent browser trace and capture indexes.
- `/api/runs/{run_id}/media/{artifact}` and
  `/api/runs/{run_id}/browser-media/{artifact}` proxy safe browser screenshots,
  raw before/after captures, and video from the Agent Controller.
- `GET /api/runs/{run_id}/proof-bundle` verifies the sealed assessment proof
  against the Coordinator result without exposing downstream credentials.

The Console caches remote Run metadata under its normal `/state/runs/<run-id>`
layout so the existing report, evidence and integrity views continue to work.
The Coordinator remains authoritative; the cache is refreshed on Run detail,
action and evidence reads. Provider keys are decrypted only for the outbound
submission and are removed before writing the local cache.

If the Coordinator URL is empty, the product retains the deterministic
simulation fallback used by local contract tests. That fallback never contacts
a target, Attacker Controller, Gateway or model provider.
