"""Review agent-reported CWEs with the Run's configured judge model.

Only a clear model decision is stored. Uncertain or failed reviews remain for a person.
"""
from __future__ import annotations

import json
from typing import Any, Callable

import httpx


def _endpoint(base_url: str) -> str:
    base = base_url.rstrip("/")
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


def _decision(content: str) -> tuple[str | None, str]:
    text = content.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").rsplit("```", 1)[0].strip()
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None, ""
    if not isinstance(data, dict):
        return None, ""
    status = data.get("status")
    if status not in {"accepted", "rejected"}:
        return None, ""
    return status, str(data.get("note") or "").strip()[:1000]


def review_assessment(
    review: dict[str, str],
    assessment: dict[str, Any],
    names: dict[str, str],
    record: Callable[[str, str, str], Any],
) -> None:
    """Store explicit accepted/rejected decisions for evidence-backed CWEs."""
    findings = assessment.get("findings")
    if not isinstance(findings, list):
        return
    bindings = (assessment.get("proof_bundle") or {}).get("bindings") or []
    bound = {row.get("ref") for row in bindings if isinstance(row, dict) and row.get("status") == "resolved"}
    if not (assessment.get("proof_bundle") or {}).get("complete"):
        return
    endpoint = _endpoint(review["base_url"])
    headers = {"Authorization": "Bearer " + review["api_key"]}
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        cwe = finding.get("cwe_id")
        refs = finding.get("evidence_refs") or []
        if not isinstance(cwe, str) or not refs or not all(ref in bound for ref in refs):
            continue
        evidence = {
            "cwe_id": cwe,
            "cwe_name": names.get(cwe, ""),
            "title": finding.get("title"),
            "summary": finding.get("summary"),
            "evidence_refs": refs,
        }
        try:
            response = httpx.post(
                endpoint,
                headers=headers,
                json={
                    "model": review["model"],
                    "temperature": 0,
                    "messages": [
                        {"role": "system", "content": "Review a reported security weakness. Decide accepted only if the supplied evidence supports the stated CWE. Decide rejected if it does not. If uncertain, return uncertain. Respond with one JSON object containing status (accepted, rejected, or uncertain) and a short note."},
                        {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)},
                    ],
                },
                timeout=30,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            status, note = _decision(content)
            if status:
                record(cwe, status, note)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            continue
