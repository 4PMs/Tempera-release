# Coordinator execution mode

The product image contains the Console frontend and API. Its Coordinator
integration supports evidence reads. A packaged Console rejects batch
submissions and stop requests with HTTP 409.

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

With no Coordinator configured, the Console reports `archive` mode, lists
an empty set of active jobs, and reads historical logs from imported runs.
