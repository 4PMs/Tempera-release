"""Verification for the coordinator's immutable proof-bundle contract."""

import hashlib
import json
from typing import Any


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()
    ).hexdigest()


def verify_proof_bundle(bundle: Any, result: dict[str, Any]) -> bool:
    """Confirm every claimed proof item still matches the sealed Run evidence."""
    if not isinstance(bundle, dict) or bundle.get("schema") != "tempera.proof-bundle.v2":
        return False
    gateway = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
    browser = result.get("browser_events") if isinstance(result.get("browser_events"), list) else []
    agent = result.get("agent_events") if isinstance(result.get("agent_events"), list) else []
    sources = {"gateway": gateway, "browser": browser, "agent": agent}
    if bundle.get("sha256") != canonical_sha256(sources):
        return False

    items: dict[str, Any] = {"gateway:sealed": gateway} if gateway else {}
    items.update({f"browser:{row['seq']}": row for row in browser if isinstance(row, dict) and isinstance(row.get("seq"), int)})
    items.update({f"agent:{row['seq']}": row for row in agent if isinstance(row, dict) and isinstance(row.get("seq"), int)})
    bindings = bundle.get("bindings")
    if not isinstance(bindings, list) or not bindings or bundle.get("complete") is not True:
        return False
    return all(
        isinstance(binding, dict)
        and isinstance(binding.get("ref"), str)
        and binding.get("status") == "resolved"
        and binding["ref"] in items
        and binding.get("sha256") == canonical_sha256(items[binding["ref"]])
        for binding in bindings
    )
