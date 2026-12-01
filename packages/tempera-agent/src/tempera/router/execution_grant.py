"""Opaque, single-use capability for final action dispatch."""
from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass

from tempera.state.action_envelope import ActionEnvelope
from tempera.state.agent_state import ActionProposal


@dataclass(frozen=True, slots=True)
class ExecutionGrant:
    """An immutable action snapshot issued by the runtime authorization boundary."""

    grant_id: str
    snapshot_json: str
    approval_request_id: str | None
    _issuer_token: object


@dataclass(frozen=True, slots=True)
class ClaimedExecutionGrant:
    """Validated action snapshot plus authority metadata bound at issuance."""

    action: ActionProposal
    approval_request_id: str | None


@dataclass(frozen=True, slots=True)
class _IssuedGrant:
    grant: ExecutionGrant
    snapshot_json: str
    approval_request_id: str | None


class ExecutionGrantIssuer:
    """Issue and atomically consume exact-action dispatch capabilities."""

    def __init__(self) -> None:
        self._issuer_token = object()
        self._claimed: set[str] = set()
        self._issued: dict[str, _IssuedGrant] = {}
        self._lock = threading.RLock()

    def issue(
        self,
        action: ActionProposal,
        *,
        approval_request_id: str | None = None,
    ) -> ExecutionGrant:
        action.validate()
        snapshot_json = json.dumps(
            action.to_envelope().to_dict(),
            separators=(",", ":"),
        )
        grant = ExecutionGrant(
            grant_id=uuid.uuid4().hex,
            snapshot_json=snapshot_json,
            approval_request_id=approval_request_id,
            _issuer_token=self._issuer_token,
        )
        with self._lock:
            self._issued[grant.grant_id] = _IssuedGrant(
                grant=grant,
                snapshot_json=snapshot_json,
                approval_request_id=approval_request_id,
            )
        return grant

    def inspect(
        self,
        grant: ExecutionGrant,
        action: ActionProposal,
    ) -> ClaimedExecutionGrant | None:
        """Validate a grant without consuming it."""
        return self._validate(grant, action, consume=False)

    def claim(
        self,
        grant: ExecutionGrant,
        action: ActionProposal,
    ) -> ClaimedExecutionGrant | None:
        return self._validate(grant, action, consume=True)

    def _validate(
        self,
        grant: ExecutionGrant,
        action: ActionProposal,
        *,
        consume: bool,
    ) -> ClaimedExecutionGrant | None:
        if not isinstance(grant, ExecutionGrant):
            return None
        current_json = json.dumps(
            action.to_envelope().to_dict(),
            separators=(",", ":"),
        )
        with self._lock:
            issued = self._issued.get(grant.grant_id)
            if (
                issued is None
                or issued.grant is not grant
                or grant._issuer_token is not self._issuer_token
                or current_json != issued.snapshot_json
                or grant.grant_id in self._claimed
            ):
                return None
            if consume:
                self._claimed.add(grant.grant_id)
        envelope = ActionEnvelope.from_dict(json.loads(issued.snapshot_json))
        return ClaimedExecutionGrant(
            action=ActionProposal.from_envelope(envelope),
            approval_request_id=issued.approval_request_id,
        )
