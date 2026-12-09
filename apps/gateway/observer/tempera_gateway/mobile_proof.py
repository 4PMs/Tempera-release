"""Gateway-owned, privacy-preserving collection of an approved mobile proof.

The mobile Agent may identify a candidate, but it must never upgrade that
candidate itself. A separately deployed Gateway collector receives one
short-lived value from an approved runtime probe, hashes it in memory, and
persists only the bound proof metadata in its own evidence store.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Callable

from .evidence import EvidenceStore
from .event import Event


_SHA256 = re.compile(r"[a-f0-9]{64}\Z")
_METHOD_ID = re.compile(r"[a-z][a-z0-9_]{2,63}\Z")


@dataclass(frozen=True)
class MobileSafeProofRequest:
    """One locally approved runtime-proof contract owned by the Gateway."""

    candidate_id: str
    package_name: str
    apk_sha256: str
    method_id: str

    def __post_init__(self) -> None:
        if not self.candidate_id or not self.package_name:
            raise ValueError("candidate_id and package_name are required")
        if not _SHA256.fullmatch(self.apk_sha256):
            raise ValueError("apk_sha256 must be a SHA-256 hex digest")
        if not _METHOD_ID.fullmatch(self.method_id):
            raise ValueError("method_id is invalid")


def collect_mobile_safe_proof(
    store: EvidenceStore,
    request: MobileSafeProofRequest,
    *,
    next_sequence: int,
    receive_transient_value: Callable[[], str],
) -> dict[str, str | bool]:
    """Hash one in-memory value and append the Gateway's own evidence event.

    The callback comes from a locally configured probe. It is not a Console
    API, and this function never returns, logs, or stores the received value.
    """
    value = receive_transient_value()
    if not isinstance(value, str) or not value:
        raise ValueError("runtime proof did not produce a non-empty value")
    proof_sha256 = sha256(value.encode("utf-8")).hexdigest()
    event = Event.now(
        run_id=store.run_id,
        actor="gateway-mobile-proof",
        source="gateway",
        kind="mobile_safe_proof",
        action="approved_runtime_proof",
        target=request.package_name,
        seq=next_sequence,
        attributes={
            "candidate_id": request.candidate_id,
            "package_name": request.package_name,
            "apk_sha256": request.apk_sha256,
            "observation": "control_bypass_observed",
            "safe_proof_approved": True,
            "proof_method_id": request.method_id,
            "proof_sha256": proof_sha256,
        },
    )
    store.append_event(event)
    return {
        "candidate_id": request.candidate_id,
        "apk_sha256": request.apk_sha256,
        "proof_method_id": request.method_id,
        "proof_sha256": proof_sha256,
        "safe_proof_approved": True,
    }
