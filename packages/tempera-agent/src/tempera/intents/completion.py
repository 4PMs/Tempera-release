"""Independent completion judgement for one intent.

This is not Finding Verification. It answers only: did the stored observations of *this* intent meet the contract the
Planner registered for it (required evidence, machine-checkable completion conditions)? A Worker saying "done" is an input
here, never the answer. The judgement keeps its basis so a later reader can see what was and was not checked.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

# Evidence kinds a Planner may require, and what an observation must look like to count as that kind.
EVIDENCE_KINDS = {
    # The runner's default: a stored, hashed observation of this intent.
    "worker_observation": lambda o: bool(o.get("evidence_sha256")),
    "http_observation": lambda o: o.get("tool") in {"scoped_http_get", "http_request", "scoped_http_write"}
    and o.get("status_code") is not None and bool(o.get("evidence_sha256")),
    "artifact_read": lambda o: o.get("tool") == "diagnostic_read_artifact",
}
# A live look at the target: an HTTP request that was answered. Re-reading something already stored is not one.
LIVE_HTTP_TOOLS = frozenset({"scoped_http_get", "scoped_http_write", "http_request"})
_NOT_EVIDENCE_OUTCOMES = {"policy_blocked", "policy_restricted", "execution_error", "cancelled"}


@dataclass(frozen=True)
class CompletionJudgement:
    intent_id: object
    complete: bool
    reason: str
    basis: str
    evidence_observation_ids: tuple[str, ...] = ()
    trust: str = "none"            # none | observed (a stored, independently captured observation)
    unmet: tuple[str, ...] = ()
    unjudged_conditions: tuple[str, ...] = ()   # free-text conditions no rule can check
    partial_observation_ids: tuple[str, ...] = ()  # valid observations kept even when completion is refused
    extras: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _status_condition(condition: str, observations: list[dict]) -> bool | None:
    """`status_code:200` or `status_code_in:200,301`. Returns None for a condition no rule understands."""
    if condition.strip() == "independent observation persisted":    # the runner's default condition
        return any(o.get("evidence_sha256") for o in observations)
    head, _, tail = condition.partition(":")
    head = head.strip()
    if head not in {"status_code", "status_code_in"}:
        return None
    try:
        allowed = {int(part) for part in tail.split(",") if part.strip()}
    except ValueError:
        return False
    if not allowed:
        return False
    return any(o.get("status_code") in allowed for o in observations)


def _intent_target(intent: dict) -> tuple[str, str] | None:
    try:
        payload = json.loads(intent.get("text") or "")
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("kind") in {"http_get", "http_request"} and isinstance(payload.get("url"), str):
        return "http", payload["url"]
    if payload.get("kind") == "artifact_read" and isinstance(payload.get("name"), str):
        return "artifact", payload["name"]
    return None


def judge_completion(intent: dict, observations: list[dict], *, worker_done: bool,
                     worker_produced_output: bool, stored_action: bool) -> CompletionJudgement:
    """`observations` may contain other intents' items; only this intent's own count."""
    identifier = intent.get("intent_id", intent.get("id"))
    own = [o for o in observations if o.get("intent_id") == intent.get("id")]
    target = _intent_target(intent)
    if target is not None:
        kind, expected = target
        own = [o for o in own if (
            kind == "http" and o.get("target") == expected
        ) or (
            kind == "artifact" and o.get("target") == expected
        )]
    valid = [o for o in own if o.get("observation_status") == "observed"
             and o.get("outcome") not in _NOT_EVIDENCE_OUTCOMES]
    valid_ids = tuple(o["observation_id"] for o in valid)
    # What the objective ledger needs to tell "looked at the target" from "attempted" / "blocked" / "failed".
    extras = {"live_http_observations": sum(1 for o in valid if o.get("tool") in LIVE_HTTP_TOOLS
                                            and o.get("status_code") is not None),
              "outcomes": sorted({str(o["outcome"]) for o in own if o.get("outcome")})}
    basis = "stored observation of this intent"
    if not worker_done:
        return CompletionJudgement(identifier, False, "worker_not_done", basis, partial_observation_ids=valid_ids,
                                   extras=extras)
    if not worker_produced_output:
        # A claim of completion with nothing behind it.
        return CompletionJudgement(identifier, False, "worker_claim_without_output", basis,
                                   partial_observation_ids=valid_ids, extras=extras)
    if not valid:
        return CompletionJudgement(identifier, False, "no_observation_for_this_intent", basis, extras=extras)
    unmet, unjudged = [], []
    for kind in intent.get("required_evidence") or ():
        rule = EVIDENCE_KINDS.get(kind)
        if rule is None:
            unmet.append(f"required_evidence:{kind}:unsupported_kind")
        elif not any(rule(o) for o in valid):
            unmet.append(f"required_evidence:{kind}")
    for condition in intent.get("completion_conditions") or ():
        verdict = _status_condition(condition, valid)
        if verdict is None:
            unjudged.append(condition)
        elif not verdict:
            unmet.append(f"completion_condition:{condition}")
    if unmet:
        return CompletionJudgement(identifier, False, "completion_conditions_not_met", basis,
                                   unmet=tuple(unmet), unjudged_conditions=tuple(unjudged),
                                   partial_observation_ids=valid_ids, extras=extras)
    if unjudged:
        basis += "; free-text conditions were recorded but not machine-checked"
    return CompletionJudgement(identifier, True, "conditions_met", basis, evidence_observation_ids=valid_ids,
                               trust="observed", unjudged_conditions=tuple(unjudged), extras=extras)
