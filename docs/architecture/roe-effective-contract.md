# Effective RoE contract

The Console keeps the existing RoE JSON and `roe-run-snapshot.v1` contract. On approval and Run admission it also records an additive `effective_roe` view with schema `effective-roe.v1`.

## Responsibilities

- Capability is exposed by the Agent capability contract; it is not customer authorization.
- Authorization is the approved engagement RoE, environment binding, scope, objectives, action restrictions, and operational limits.
- Impact is the `compiled_policy.impact_policy` consumed by the existing Agent `ActionBoundary`.
- Verification is evidence/compliance state; Safe Proof selection is not verification success.

## Current precedence

1. `ScopeGuard` and asset scope deny out-of-scope actions.
2. `RestraintEngine` applies legacy destructive/mutation safeguards and approval requirements.
3. `ImpactPolicy` applies `deny > require_approval > allow` across detected categories.
4. Impact `require_approval` remains human-only; an AI recommendation cannot authorize it.
5. Gateway observation is independent evidence and does not grant authorization.

`approved_test_resources` is an ImpactPolicy conditional allow inside the Agent classifier. It does not bypass ScopeGuard or AssetStore checks, and it does not override an explicit Impact `deny` or `require_approval`; it only resolves an otherwise unclassified action. This keeps fixture resources useful without weakening a declared safety boundary.

## Enforcement declaration

`effective_roe.execution_support` records the current boundary:

- `impact_policy`: runtime enforced when configured.
- `scope_rules`: preserved in the immutable snapshot; Run operator scope is the Runtime boundary today.
- `action_rules`: catalog-only until an action catalog binding exists in the Runtime.
- `service_availability`, `residual_changes`, and `system_changes`: accepted for compatibility and reported as unsupported, not enforced.

## Compatibility

Old approved rows and old snapshots remain readable. New approvals run the same snapshot validation used at Run admission. Validity start/end ordering and future/expired windows are rejected. An explicit Run environment that differs from the approved RoE is rejected; legacy Runs that omit a Run environment remain readable and are not silently reported as environment-bound.

The effective view is additive and contributes to the existing snapshot hash. Existing Run snapshots and evidence are not rewritten.

## Follow-up gates

- Bind the Runtime action catalog to `action_rules` without weakening existing denies.
- Make Run environment/asset binding mandatory for newly created contracts while retaining a legacy read path.
- Decide whether approved test resources may override category-level Impact decisions; explicit prohibitions must continue to win.
- Move the Impact extension into the existing Native RoE form only after the Native component has equivalent round-trip and preview coverage.
