# ROE-RS masking modes

The existing path is unchanged: `RunConfig` -> Console payload -> `LocalOrchestrator` ->
`agent-config.json` -> `build_response_filter()` -> `RoeRsResponseFilter`.

| Mode | Rule masking | Local model | Allowed use | Limitation |
|---|---|---|---|---|
| `full` | On | On | Normal product default | Existing latency and model availability apply |
| `fast` | On | Off; not initialized | Only when the selected RoE tier permits the lower protection level | Unrecognised sensitive prose and values outside the deterministic patterns are not classified |
| `benchmark` | On | On | Synthetic isolated local target, benchmark Run, explicit operator approval | Never accepted for an ordinary assessment or non-local target |

Fast mode returns the locally rule-masked body for supported JSON/text content. It never falls
back to the original response when masking or filtering fails. Existing Scope-aware RoE,
Impact-aware RoE, PolicyGate, ActionBoundary, HITL/AITL, Safe Proof, Gateway Evidence,
Verification and Token Budget paths are unchanged.

`agent-config.json` records the effective `roe_rs.masking_mode`; the Console Run summary exposes
the same value. Timing records use content-free fields only (`filter_start`, rule-mask timing,
model batch timing and existing usage/failure records). Response values and sensitive text are not
written to the timing log.
