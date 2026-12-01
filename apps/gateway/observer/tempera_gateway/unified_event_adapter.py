"""P5.5 section 1/2: convert Gateway's own real HTTP-observer ``Event`` into the Agent-side P5
Unified Event contract (``tempera.evidence.unified_event.UnifiedEvent``), without altering or
losing the original ``Event`` record Gateway already writes.

This module intentionally does not import the vendored agent package -- Gateway and the agent
runtime are separately deployed processes, so ``UnifiedEvent`` is reproduced here as a plain,
schema-compatible dict rather than importing a dataclass from a different deployable. The shape
(field names, the ``(run_id, source, event_id)`` identity rule, and the ``observed_by`` integrity
requirement on ``dispatch_confirmed``/``target_received``/``impact_observed``) is kept identical to
``attacker-controller/runtime/vendor/tempera/evidence/unified_event.py`` on purpose -- do not
diverge the two shapes without updating both.

The Agent's HttpExecutor may carry the exact PolicyGate identity in internal ``X-Tempera-*``
headers. The Gateway records and forwards those values only when present; it never invents a
decision or policy identity. Legacy/benchmark requests therefore continue to produce ``None``
for the policy fields. The older deployment note below is retained only as historical context.
Gateway does not currently receive ``decision_id``/``policy_id``/``policy_version``/
``policy_snapshot_hash`` on any request (no such header is sent by the Agent's HttpExecutor as of
P5.5) -- per the P5.5 spec's own instruction ("decision_id (寃利?媛?ν븷 ?뚮쭔)"), this adapter leaves
those fields ``None`` rather than guessing. Joining a Gateway-observed event to the PolicyGate
decision that authorized it happens one layer up, at Run Evidence Assembly, using ``action_id`` as
the join key -- never here.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .event import Event

UNIFIED_EVENT_SCHEMA_VERSION = "p5-unified-event-0.1"

_SELF_REPORTING_SOURCES = {"agent"}


class UnifiedEventError(ValueError):
    pass


def _require_independent_observer(event_type: str, observed_by: str | None) -> None:
    if not observed_by or observed_by in _SELF_REPORTING_SOURCES:
        raise UnifiedEventError(
            f"{event_type} requires an observer independent of the agent (e.g. 'gateway'); "
            "agent self-reporting is not enough"
        )


def unified_event_dict(
    *,
    event_id: str,
    run_id: str,
    source: str,
    event_type: str,
    action_id: str | None = None,
    parent_action_id: str | None = None,
    decision_id: str | None = None,
    request_id: str | None = None,
    policy_id: str | None = None,
    policy_version: str | None = None,
    policy_snapshot_hash: str | None = None,
    action_digest: str | None = None,
    evidence_ref: dict[str, Any] | None = None,
    attributes: dict[str, Any] | None = None,
    timestamp: datetime | None = None,
) -> dict[str, Any]:
    """Build one Unified Event as a plain dict, enforcing the same integrity rule
    ``UnifiedEvent.__post_init__`` enforces on the Agent side, for the stages that need it."""
    attrs = dict(attributes or {})
    if event_type == "dispatch_confirmed" or event_type in ("target_received", "impact_observed"):
        _require_independent_observer(event_type, attrs.get("observed_by"))
    ts = timestamp or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        raise UnifiedEventError("timestamp must include a timezone")
    return {
        "event_id": event_id,
        "run_id": run_id,
        "action_id": action_id,
        "parent_action_id": parent_action_id,
        "decision_id": decision_id,
        "request_id": request_id,
        "policy_id": policy_id,
        "policy_version": policy_version,
        "policy_snapshot_hash": policy_snapshot_hash,
        "action_digest": action_digest,
        "timestamp": ts.isoformat(),
        "source": source,
        "event_type": event_type,
        "evidence_ref": dict(evidence_ref) if evidence_ref is not None else None,
        "attributes": attrs,
    }


def gateway_events_for_observed_request(
    event: Event, *, bound_action_id: str | None, upstream_error: str | None, status: int,
) -> list[dict[str, Any]]:
    """The real upstream-forwarding confirmation point, translated into Unified Events.

    Called from ``web.py`` at the exact place it already builds its own ``observed_event`` -- i.e.
    *after* Gateway's own process has actually attempted the outbound call to the real target
    (``requests.request(...)`` in ``forward_request``), never merely upon receiving the Agent's
    request. This is what makes ``dispatch_confirmed`` here a genuine independent-observer claim
    rather than a relabeled Agent self-report:

    - ``upstream_error`` set (the outbound call raised before any response) -> ``dispatch_uncertain``
      only. Gateway attempted the send but cannot confirm what, if anything, reached the target.
    - no ``upstream_error`` (a real response, even an error status, came back from the target)
      -> both ``dispatch_confirmed`` (the send is now confirmed) and ``response_received`` (a real
      response was observed) are emitted, both carrying ``attributes["observed_by"] = "gateway"``.

    ``target_received``/``impact_observed`` are deliberately NOT produced here: an HTTP response
    (even 2xx) is not, by itself, independent confirmation the target *received and acted on* the
    request in the sense those two stages require (see this module's and ``unified_event.py``'s
    docstrings) -- producing them needs a target-side or packet-capture signal this function does
    not have.
    """
    base = dict(
        event_id=event.event_id or "",
        run_id=event.run_id,
        source="gateway",
        action_id=bound_action_id,
        request_id=event.request_id,
        timestamp=event.timestamp,
    )
    identity = event.attributes.get("policy_identity") if isinstance(event.attributes, dict) else {}
    if isinstance(identity, dict):
        for field in ("decision_id", "policy_id", "policy_version", "policy_snapshot_hash", "action_digest"):
            if identity.get(field) is not None:
                base[field] = str(identity[field])
        identity_status = identity.get("identity_status")
    else:
        identity_status = None
    attributes = {"observed_by": "gateway"}
    if identity_status:
        attributes["identity_status"] = str(identity_status)
    if upstream_error:
        return [unified_event_dict(
            **base, event_type="dispatch_uncertain",
            attributes={**attributes, "upstream_error": upstream_error},
        )]
    return [
        unified_event_dict(
            **base, event_type="dispatch_confirmed",
            attributes=attributes,
        ),
        unified_event_dict(
            **{**base, "event_id": (base["event_id"] or "") + ":response"},
            event_type="response_received",
            attributes={**attributes, "status": status},
        ),
    ]

