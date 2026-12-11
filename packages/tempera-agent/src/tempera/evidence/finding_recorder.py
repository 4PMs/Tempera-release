"""Ground Planner finding proposals in committed HTTP facts and traffic."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from tempera.agent.coordination import FindingRequest
from tempera.db.assets import asset_key
from tempera.evidence.store import EvidenceStore

if TYPE_CHECKING:
    from tempera.verification.claims import ClaimSpec

_DIGEST = re.compile(r"sha256=([0-9a-f]{64})")


@dataclass(frozen=True)
class PreparedFinding:
    """A proposal whose graph, traffic, blobs, and endpoint were verified."""

    source_intent_id: int
    fact_ids: tuple[int, ...]
    name: str
    severity: str
    summary: str
    evidence: tuple[tuple[str, str], ...]
    endpoint_key: str
    cwe_id: str | None = None
    task_id: int | None = None
    claim_spec: "ClaimSpec | None" = None
    cvss_vector: str | None = None
    cvss_rationale: str | None = None


class FindingRecorder:
    """Prepare only evidence-backed findings for TaskStore's atomic commit."""

    def __init__(self, evidence: EvidenceStore):
        self.evidence = evidence
        self.tasks = evidence.tasks

    def prepare(self, task_id: int, requests) -> tuple[PreparedFinding, ...]:
        prepared = []
        for request in requests:
            if not isinstance(request, FindingRequest):
                raise TypeError("invalid Planner finding request")
            prepared.append(self._prepare_one(task_id, request))
        return tuple(prepared)

    def _prepare_one(self, task_id: int, request: FindingRequest) -> PreparedFinding:
        with self.tasks._connect(write=False) as db:
            task = self.tasks._task(db, task_id)
            intent = db.execute(
                "SELECT state,text FROM nodes WHERE id=? AND exploration_id=? AND kind='intent'",
                (request.source_intent_id, task["exploration_id"]),
            ).fetchone()
            # `blocked` is accepted only for what it still holds: an intent whose completion the Verification Agent
            # refused keeps the facts it observed. The facts-and-traffic checks below are the actual grounding.
            if intent is None or intent["state"] not in ("done", "blocked"):
                raise ValueError("finding source must be a completed task intent")
            try:
                encoded_intent = json.loads(intent["text"])
            except (TypeError, ValueError):
                raise ValueError("finding source must be an HTTP intent") from None
            if (not isinstance(encoded_intent, dict)
                    or encoded_intent.get("kind") not in {"http_get", "http_request"}
                    or not isinstance(encoded_intent.get("url"), str)):
                raise ValueError("finding source must be an HTTP intent")

            if not request.fact_ids or len(set(request.fact_ids)) != len(request.fact_ids):
                raise ValueError("finding must cite unique confirmed facts")
            placeholders = ",".join("?" for _ in request.fact_ids)
            facts = db.execute(
                "SELECT n.id,n.text FROM nodes n JOIN edges e ON e.target=n.id "
                f"WHERE n.id IN ({placeholders}) AND n.exploration_id=? "
                "AND n.kind='fact' AND n.state='confirmed' AND e.source=? "
                "AND e.relation='yields' ORDER BY n.id",
                (*request.fact_ids, task["exploration_id"], request.source_intent_id),
            ).fetchall()
            if {row["id"] for row in facts} != set(request.fact_ids):
                raise ValueError("finding facts must be yielded by the cited intent")

            has_traffic = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='traffic_captures'"
            ).fetchone()
            if has_traffic is None:
                raise ValueError("finding requires captured HTTP traffic")
            captures = db.execute(
                "SELECT status_code,response_sha256 FROM traffic_captures "
                "WHERE task_id=? AND intent_id=? ORDER BY id",
                (task_id, request.source_intent_id),
            ).fetchall()
            if not captures:
                raise ValueError("finding requires captured HTTP traffic")
            if not any(db.execute(
                "SELECT 1 FROM action_attempts WHERE task_id=? AND intent_id=? "
                "AND status IN ('filtered','filter_bypassed') AND status_code=?",
                (task_id, request.source_intent_id, capture["status_code"]),
            ).fetchone() for capture in captures):
                raise ValueError("finding traffic is not backed by a completed action")

        capture_digests = {capture["response_sha256"] for capture in captures}
        evidence_digests = []
        for fact in facts:
            fact_digests = set(_DIGEST.findall(fact["text"])) & capture_digests
            if not fact_digests:
                raise ValueError("finding fact does not cite its captured response")
            for digest in sorted(fact_digests):
                if digest not in evidence_digests:
                    self.evidence.read(digest)
                    evidence_digests.append(digest)

        return PreparedFinding(
            source_intent_id=request.source_intent_id,
            fact_ids=request.fact_ids,
            name=request.name,
            severity=request.severity,
            summary=request.summary,
            evidence=tuple((digest, "proof") for digest in evidence_digests),
            endpoint_key=asset_key("endpoint", encoded_intent["url"]),
            cwe_id=request.cwe_id,
            task_id=task_id,
            claim_spec=request.claim_spec,
            cvss_vector=request.cvss_vector,
            cvss_rationale=request.cvss_rationale,
        )
