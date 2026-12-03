# Run / Action correlation with the independent Gateway (proposal)

Status: **proposal for review by the owner of `packages/tempera-agent/src/tempera/agent/action_boundary.py`**.
Nothing here changes `action_boundary.py`. It uses the `transport=` seam that `run_assessment` already has.

## What exists today (checked in code)

| Piece | Where | Behaviour |
|---|---|---|
| Gateway observer | `apps/gateway/observer/tempera_gateway` | Reverse proxy. Records one event per request with `run_id`, `seq`, `actor`, `source: gateway`, `attributes.action_id` (when the request carries `X-Tempera-Action-Id`), method, path, status, response size. Needs `X-Tempera-Gateway-Control` on every request. No manifest, no response hash. |
| Agent transport | `RequestsHttpTransport` (`action_boundary.py`) | Sends `action.headers` only. No action id, no Gateway control header. |
| Agent run id | `runner.py` | `uuid4().hex`, unknown before the run starts. |
| Verifier input | `verification/reader.py` `GatewayEvidenceReader` | Trusts Gateway evidence only with a manifest next to `events.jsonl`: `run_id` equal to the agent run dir name, `files[events.jsonl]` with `sha256` and `bytes`, `independent: true`, `source` not `local-agent-transport`, `access.read: true`; each event needs `independent: true`, an `observed_by` that is not agent/worker, and a matching `action_id` (or response hash). |
| Verdict | `verification/verifier.py` | `VERIFIED` only with a supported claim, valid integrity, `INDEPENDENT_CONFIRMED` provenance and a matched endpoint. |

## Gaps this proposal closes

1. **One identifier from the start.** `config.run_id` (32 lowercase hex) is used as the run directory name. The same value starts the Gateway session (`--run`). Without it the manifest `run_id` can never equal the run dir name.
2. **Action identity on the wire.** A transport wrapper (`agent/gateway_link.py`) adds `X-Tempera-Action-Id: <action.action_id>` and `X-Tempera-Gateway-Control: <token>`. The token is read from the environment variable named in `gateway.control_token_env` at call time. It is never written to config, run files, reports or logs.
3. **Sealed, Gateway-signed export.** The Gateway side (`tempera-gateway seal`) writes `events.jsonl` + `manifest.json` after the session ends. The agent never writes or edits these files.
4. **Post-run verification.** In-run verification cannot see a sealed export (the session is still open). After the session is sealed, `verification/post_run.py` re-evaluates the **same run's** findings with the sealed export and writes `verification-gateway.json` next to the in-run `verification-shadow.json`. The in-run file is left as it was.

## Rules that stay as they are

- Agent-only evidence stays `agent_only`. A Gateway export that is missing, unsealed, for another run id, or whose hashes do not match gives `unavailable`/`mismatch`, never `independent_confirmed`.
- Comparing two different runs by hand is not a correlation result for either run.
- Shadow mode stays on. Nothing here enables enforcement.

## Questions for the `action_boundary.py` owner

1. Is wrapping the transport (composition, no change to `RequestsHttpTransport`) acceptable, or do you prefer the header to be added in `RequestsHttpTransport` itself?
2. Is `action.action_id` assigned before `self.transport(action)` in every code path (retries, approval resume)? The wrapper relies on it.
3. Should the response SHA-256 also be sent to the Gateway (it cannot see filtered bodies), or is action id + method + URL + status enough?
