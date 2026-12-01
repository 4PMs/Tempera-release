"""When two reported findings are the same security problem, and the one count everything uses.

Two observations are one finding only when **all** of these agree:

* the same endpoint (scheme, host, port, path and query, canonicalised);
* the same stored evidence (the same response digests);
* the same claim (type and parameters), when a claim was made. Without a claim the title must also match, because the same response
  can honestly show two different problems and nothing else says which one was meant.

A URL alone does not merge (two different problems can live on one URL) and a CWE alone does not merge (the same problem is
reported under different CWEs from one Run to the next, and the same CWE names unrelated problems). The CWE ids and titles the
observations used are kept on the merged finding.

Nothing is deleted: callers keep every observation and add the merged view next to it. The verification history of each observation
stays on the observation; the merged finding only summarises it.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}
_DEFAULT_PORTS = {"http": 80, "https": 443}
STATES = ("verified", "refuted", "inconclusive", "not_verified")


def canonical_endpoint(url: Any) -> str | None:
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if not scheme or not host:
        return None
    netloc = host if port is None or port == _DEFAULT_PORTS.get(scheme) else f"{host}:{port}"
    path = parts.path.rstrip("/") or "/"
    query = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return f"{scheme}://{netloc}{path}" + (f"?{query}" if query else "")


def claim_signature(claim: Any) -> str | None:
    if not isinstance(claim, dict) or not isinstance(claim.get("claim_type"), str):
        return None
    parameters = claim.get("parameters") if isinstance(claim.get("parameters"), dict) else {}
    return json.dumps([claim["claim_type"], sorted((str(k), str(v)) for k, v in parameters.items())], ensure_ascii=False)


def identity_key(observation: dict[str, Any]) -> str:
    """A stable key for the finding an observation belongs to. Observations that cannot be compared never share a key."""
    endpoint = canonical_endpoint(observation.get("endpoint_key") or observation.get("target_url"))
    evidence = sorted(ref for ref in observation.get("evidence_refs") or [] if isinstance(ref, str))
    claim = claim_signature(observation.get("claim"))
    if endpoint is None or not evidence:
        # Not enough to say two are the same: each stays its own finding.
        basis: list[Any] = ["unmatched", observation.get("_index")]
    elif claim is not None:
        basis = [endpoint, evidence, claim]
    else:
        basis = [endpoint, evidence, None, str(observation.get("name") or "").strip().casefold()]
    return hashlib.sha256(json.dumps(basis, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def _state(observation: dict[str, Any]) -> str:
    state = observation.get("verification_state")
    return state if state in STATES else "not_verified"


def merge(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The findings the observations add up to, each pointing back at its observations by position. The input is not changed."""
    groups: dict[str, list[int]] = {}
    for index, observation in enumerate(observations):
        key = identity_key({**observation, "_index": index})
        groups.setdefault(key, []).append(index)
    merged = []
    for key, indexes in groups.items():
        members = [observations[i] for i in indexes]
        severities = [m.get("severity") for m in members if m.get("severity") in SEVERITY_ORDER]
        states = sorted({_state(m) for m in members}, key=STATES.index)
        first = members[0]
        merged.append({
            "key": key,
            "name": first.get("name"),
            "names": list(dict.fromkeys(m.get("name") for m in members if m.get("name"))),
            "severity": max(severities, key=SEVERITY_ORDER.__getitem__) if severities else None,
            "endpoint_key": first.get("endpoint_key"),
            "evidence_refs": list(dict.fromkeys(ref for m in members for ref in m.get("evidence_refs") or [])),
            "claim": first.get("claim"),
            "cwe_ids": list(dict.fromkeys(m.get("cwe_id") for m in members if m.get("cwe_id"))),
            "observation_indexes": indexes,
            "observation_count": len(indexes),
            # One state when the observations agree, otherwise "mixed": never a quiet pick of the best or the worst.
            "verification_state": states[0] if len(states) == 1 else "mixed",
            "states": states,
        })
    return merged


def counts(observations: list[dict[str, Any]], merged: list[dict[str, Any]]) -> dict[str, Any]:
    by_state: dict[str, int] = {}
    for finding in merged:
        by_state[finding["verification_state"]] = by_state.get(finding["verification_state"], 0) + 1
    return {"observations": len(observations), "unique": len(merged), "by_state": by_state}
