"""Read one sealed, independently observed mobile Safe Proof event.

The existing Gateway owns its export and manifest.  This reader deliberately
accepts only a hash-checked event from that sealed export; it never trusts an
Agent result, Console request, or an unsealed local JSON file as proof.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .verification import MobileVerificationEvidence

_SHA256 = re.compile(r"[a-f0-9]{64}\Z")
_METHOD_ID = re.compile(r"[a-z][a-z0-9_]{2,63}\Z")


def read_mobile_safe_proof(
    export_dir: str | Path,
    *,
    run_id: str,
    candidate_id: str,
    apk_sha256: str,
) -> MobileVerificationEvidence | None:
    """Return one bound Safe Proof only when the Gateway export checks out.

    A future mobile-aware Gateway/observer writes a minimal event with
    ``kind: mobile_safe_proof`` and its non-sensitive ``mobile`` attributes.
    The Runner does not create these events, so it cannot verify itself.
    """
    export = Path(export_dir)
    manifest_path, events_path = export / "manifest.json", export / "events.jsonl"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        body = events_path.read_bytes()
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("run_id") != run_id or manifest.get("independent") is not True:
        return None
    entry = next((item for item in manifest.get("files", [])
                  if isinstance(item, dict) and item.get("path") == "events.jsonl"), None)
    if not isinstance(entry, dict) or entry.get("sha256") != hashlib.sha256(body).hexdigest():
        return None
    for line in body.decode("utf-8", "strict").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            return None
        if not isinstance(event, dict) or event.get("run_id") != run_id:
            continue
        attributes = event.get("attributes") if isinstance(event.get("attributes"), dict) else event.get("mobile")
        if event.get("kind") != "mobile_safe_proof" or not isinstance(attributes, dict):
            continue
        if (attributes.get("candidate_id") != candidate_id or attributes.get("apk_sha256") != apk_sha256
                or attributes.get("observation") != "control_bypass_observed"
                or attributes.get("safe_proof_approved") is not True
                or not isinstance(attributes.get("proof_method_id"), str)
                or not _METHOD_ID.fullmatch(attributes["proof_method_id"])
                or not isinstance(attributes.get("proof_sha256"), str)
                or not _SHA256.fullmatch(attributes["proof_sha256"])):
            continue
        return MobileVerificationEvidence(
            candidate_id=candidate_id,
            apk_sha256=apk_sha256,
            source="independent_gateway",
            safe_proof_approved=True,
            observation="control_bypass_observed",
            integrity_verified=True,
            proof_method_id=attributes["proof_method_id"],
            proof_sha256=attributes["proof_sha256"],
        )
    return None
