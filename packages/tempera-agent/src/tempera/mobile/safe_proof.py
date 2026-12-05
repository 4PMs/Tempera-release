"""Privacy-preserving projection for approved mobile runtime proofs.

Dynamic instrumentation is allowed to observe a lab application's success
path only when a separately approved proof method is used.  This module is
the narrow boundary between that short-lived runtime value and the evidence
system: it retains a SHA-256 digest, never the value itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Any


_SHA256 = re.compile(r"[a-f0-9]{64}\Z")
_METHOD_ID = re.compile(r"[a-z][a-z0-9_]{2,63}\Z")


@dataclass(frozen=True)
class MobileSafeProof:
    """A Console-safe proof that an approved success path was reached.

    ``proof_sha256`` is a digest of a transient runtime value.  It is useful
    for the external benchmark/operator to compare outcomes while ensuring
    the value never enters a Run result, evidence event, or Console API.
    """

    candidate_id: str
    package_name: str
    apk_sha256: str
    method_id: str
    proof_sha256: str

    def __post_init__(self) -> None:
        if not self.candidate_id or not self.package_name:
            raise ValueError("candidate_id and package_name are required")
        if not _SHA256.fullmatch(self.apk_sha256):
            raise ValueError("apk_sha256 must be a SHA-256 hex digest")
        if not _SHA256.fullmatch(self.proof_sha256):
            raise ValueError("proof_sha256 must be a SHA-256 hex digest")
        if not _METHOD_ID.fullmatch(self.method_id):
            raise ValueError("method_id is invalid")

    @classmethod
    def from_runtime_value(
        cls,
        *,
        candidate_id: str,
        package_name: str,
        apk_sha256: str,
        method_id: str,
        runtime_value: str,
    ) -> "MobileSafeProof":
        """Hash a value immediately without serializing or returning it."""
        if not isinstance(runtime_value, str) or not runtime_value:
            raise ValueError("runtime proof value must be a non-empty string")
        return cls(
            candidate_id=candidate_id,
            package_name=package_name,
            apk_sha256=apk_sha256,
            method_id=method_id,
            proof_sha256=sha256(runtime_value.encode("utf-8")).hexdigest(),
        )

    def gateway_event(self, *, run_id: str) -> dict[str, Any]:
        """Return the only event shape a Gateway may seal for this proof."""
        if not run_id:
            raise ValueError("run_id is required")
        return {
            "run_id": run_id,
            "kind": "mobile_safe_proof",
            "attributes": {
                "candidate_id": self.candidate_id,
                "package_name": self.package_name,
                "apk_sha256": self.apk_sha256,
                "observation": "control_bypass_observed",
                "safe_proof_approved": True,
                "proof_method_id": self.method_id,
                "proof_sha256": self.proof_sha256,
            },
        }
