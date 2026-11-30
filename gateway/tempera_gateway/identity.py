"""Deterministic run-local identities for agent actions and observations."""


def action_id(step: int) -> str:
    """Return the stable identity assigned when an agent step is proposed."""
    return f"action-{step}"


def event_id(seq: int) -> str:
    """Return the stable identity assigned to a sequenced observed event."""
    return f"event-{seq + 1:06d}"


def request_id(seq: int) -> str:
    """Return the stable identity for the HTTP request producing an event."""
    return f"request-{seq + 1:06d}"

