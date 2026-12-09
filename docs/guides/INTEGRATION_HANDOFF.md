# Integration handoff: what is done here, what each owner still has to connect

Everything below was committed without touching files that carry someone else's uncommitted work
(`runner.py`, `planner.py`, `coordination.py`, `db/tasks.py`, `local_orchestrator.py`, `local_gateway.py`, Docker files, `apps/gateway/controller/*`).

## Already working in a real Run (tested with the real runner, planner, dispatcher and boundary, scripted model)
- Impact policy: held/denied actions never reach the target (`tests/verification/test_safe_proof_in_a_run.py`).
- Safe Proof: a held action triggers the policy's pre-approved alternatives. They are re-evaluated by the same boundary, run as their own intent, and the original stays `policy_restricted` / blocked. No alternatives in the policy means nothing else is sent.

## Runner owner (`packages/tempera-agent/src/tempera/agent/runner.py`)
1. **Semantic stage (shadow).** Where `RuleBasedVerifier(reader)` is built (around the `verification_mode == "shadow"` block), optionally wrap it:
   `from tempera.verification.semantic import HybridVerifier`, `shadow_verifier = HybridVerifier(rules, reader, metered("verification"), usage)`.
   Use the metered provider so its tokens land in `usage_log` (tokenomics). Gate it behind a config key, off by default
   (`verification.semantic.enabled`). Keep `verification_mode == "enforced"` rejected.
2. **Observation outcome.** The dispatcher returns `status="policy_restricted"`, `outcome="policy_restricted"`. `classify_tool_outcome` in `methodology.py` does not know it
   (it only matters for the capability summary; the intent is already blocked). Map it to `policy_blocked` there if you want one bucket.
3. **Planner (optional).** The dispatcher accepts `safe_proof={"purpose":..., "alternatives":[{"method","url","reason"}]}`. Today nothing passes it; the policy's own list is used.
   Do not add alternatives that are not in `impact_policy.safe_proof.resources`: they would be skipped anyway.

## Orchestrator owner (`apps/console/backend/runs/local_orchestrator.py`)
1. Copy `compiled_policy.impact_policy` into the agent config (`docs/IMPACT_AWARE_ROE_HANDOFF.md`). New key since then: `approved_test_resources` (list of path prefixes; validated in `apps/console/backend/roe/contract.py`).
2. Gateway closure: `config["run_id"] = root.name`, and in `_finish` call
   `gateway_closure.close_run_evidence(root, run_id, final_status, termination_reason=reason, finalize=lambda: client.finalize(run_id), seal=lambda d: client.seal_into(run_id, d), source_dir=client.evidence_root / run_id)`
   (`docs/GATEWAY_LIFECYCLE_POLICY.md`).
3. **SQLite handles.** `sqlite3.connect(...)` used as `with sqlite3.connect(...) as db:` only ends the transaction; the file stays open until garbage collection and Windows then cannot delete it.
   This was the cause of the `PermissionError [WinError 32]` on `tasks.sqlite3` in the test teardown. Fixed in `apps/console/backend/app.py`; the same pattern is at `local_orchestrator.py` (three places: the `database, timeout=5`, `databases[-1]` and `database, timeout=0.5` connects). Wrap them in `contextlib.closing(...)`.

## Gateway / deployment owner
Commit the Controller, `local_gateway.py` and Docker changes, then rebuild from HEAD (`tempera-console:<date>.<n>-<name>`); the deployed `8efafbfa67ca` predates the last commits.
