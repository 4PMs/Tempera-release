# Comparison baselines (state on 2026-12-01)

Nothing here has been run as a comparison. This only fixes what each arm would be and what is missing.

| Arm | What it is | Status |
|---|---|---|
| Current | HEAD of this repo (rules + optional semantic stage, shadow only) | runnable once the image is rebuilt from HEAD |
| Pre-Verification Baseline | image `tempera-console:20261201.1-merged-connect` (`292ccd8af2ca`, also tagged `latest`). Has `action_boundary.py`, no `verifier.py`, no `gateway_link.py` | runnable; it is the current architecture before verification, **not Tempera 1.0** |
| Tempera 1.0 | not identified. `capability_summary` in `tempera/agent/methodology.py` names `baseline_commit: 9451fd0` with `baseline_measured: false`. That commit is in neither this repo nor `Tempera_proxmox_server`. `Tempera_proxmox_server` pins an agent commit `b845093` in its release notes | needs the repo or image that holds `9451fd0` (or the owner's statement of which is 1.0) |
| ARTEX | `../ARTEX`, `v0.7.0-420-gbecc47a` (upstream `BaaRai/ARTEX`); local image `artex:local` (`6acc9baadcf3`, built 2026-11-29, no revision label, so it is not proven to match `becc47a`) | fix by rebuilding from `becc47a`, or record that the image is unverified |

## What "same condition" needs
Same model (DeepSeek flash, same pricing schedule), same target and start state, same goal text, same step and token budget, same RoE.
ARTEX needs an LLM key, Docker, and (bench compose) host networking; it records its own token use in its own format, so tokens and cost
must be read from each side's own log, not compared from one summary.

## Differences that stay even under identical inputs
Termination states differ (Tempera: done/step_limit/waiting/failed/timeout/stopped; ARTEX has its own), coverage is measured differently,
and ARTEX has no independent-Gateway verification. A comparison has to report these as differences, not fold them into one score.
