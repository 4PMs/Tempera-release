# Impact-aware RoE handoff

The execution boundary now accepts an optional `impact_policy`. Legacy Runs
without this field keep their existing behavior.

```json
{
  "impact_policy": {
    "data_integrity": {"decision": "deny", "paths": ["/records"]},
    "business_side_effects": {"decision": "require_approval", "paths": ["/checkout"]},
    "sensitive_data": {"decision": "require_approval", "fields": ["customer_id"]},
    "unknown": "require_approval",
    "safe_proof": {
      "methods": ["GET", "HEAD"],
      "resources": ["/fixtures"],
      "techniques": ["verify exposure"]
    }
  }
}
```

The approved RoE snapshot stores this under
`compiled_policy.impact_policy`. The Agent can also consume it as a top-level
`impact_policy` for direct CLI runs. `ActionBoundary` evaluates it after scope
and before transport; `deny` stops the action and `require_approval` continues
through the existing HITL/AITL path. HTTP method and `may_modify_state` are not
used as the sole safety signal.

`SafeProofEngine` only selects policy-listed candidates. The caller must pass
each candidate back through the existing ActionBoundary authorization function;
the engine never sends a request or bypasses approval. No candidate means the
original proof remains policy-limited or unconfirmed.

## Orchestration handoff

The Orchestration owner must copy the selected snapshot field into the
Agent-facing config (`agent-config.json`) when a Console Run is created. The
following files were intentionally not changed: `TaskCoordinator`, Planner
replanning, and Console Orchestrator scheduling.
