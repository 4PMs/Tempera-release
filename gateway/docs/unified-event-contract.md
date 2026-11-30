# Tempera unified event contract (v0.3)

This contract evolves the Gateway's existing event envelope without replacing each source's native records. Source-specific facts remain in `attributes`; the common fields identify the run, observation, causal context, and source artifact.

## Common envelope

| Field | Meaning |
|---|---|
| `schema_version` | Event envelope version. New events made with `Event.now` use `0.3`. |
| `run_id`, `event_id`, `seq`, `timestamp` | Run scope, stable event identity, run-local ordering, and observation time. `seq` is ordering, not causal proof. |
| `actor`, `source`, `kind`, `action`, `target` | Who/which producer observed what class of fact and against which target. |
| `action_id` | Agent action or browser action associated with this event, when explicitly known. |
| `request_id` | HTTP/model/source request identity, when explicitly propagated or assigned by that source. |
| `span_id`, `parent_span_id` | Optional trace context. These supplement rather than replace Tempera action/request identities. |
| `links` | Explicit event-to-event relationships, each with `event_id`, `relation`, `method`, and `confidence`. |
| `evidence_ref` | Optional pointer to the source artifact and record; do not embed secrets or large raw payloads. |
| `attributes` | Sanitized, source-specific facts. Existing privacy/minimization rules remain in force. |

## Link semantics

Allowed `method` values are `explicit_id`, `propagated_context`, `temporal`, and `inferred`. Allowed confidence labels are `high`, `medium`, `low`, and `unknown`. A temporal or inferred link is never promoted to an explicit causal fact merely because timestamps or sequence numbers are close. Preserve the link and its method so later consumers can apply stricter policies.

`relation` is a source-neutral relationship label such as `caused`, `observed_during`, `parent_of`, or `associated_with`. Events may have multiple links; browser actions can therefore link to multiple HTTP requests.

## Compatibility and evidence boundary

Readers continue accepting existing 0.1 and 0.2 events. Missing correlation fields mean unknown/unavailable, not a failed correlation. New optional envelope fields do not require existing producers to provide them immediately. Source records remain authoritative for their own observations; the common event is a normalized view, not a claim that an event is independently true.

Run-level assembly should retain each source artifact's digest and record reference in a manifest. A manifest digest proves that the serialized manifest has not changed relative to that digest; it does not prove the original observation was accurate, that a correlation is causal, or that RoE/Goal/CWE conclusions follow. Those judgments must cite the specific evidence and rule version used.

## Staged adoption

1. Add and validate this envelope while preserving legacy reading.
2. Populate explicit action/request IDs at source boundaries.
3. Add causal links only when supported by propagated identifiers; label weaker fallbacks.
4. Assemble source references and hashes at Coordinator finalization.
5. Make RoE, Goal, and CWE evaluators return independent verdicts with evidence references.

