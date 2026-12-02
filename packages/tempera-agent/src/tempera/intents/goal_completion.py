"""Deterministic part of judging a goal-completion claim.

Strategy *claims* a goal is met (`prove_goal`, citing fact or finding ids). The claim is not the verdict. This module decides
what can be decided without a model and says what is left for an independent semantic judge:

* the objective's required coverage must already be covered (credited by the independent coverage judge);
* cited evidence must be observations of this objective's work, not another objective's;
* a cited finding is a model's interpretation: only the observations behind it (the facts its source intent yielded) count;
* machine-checkable acceptance criteria (``status_code:...``) must hold on the cited observations.

Whatever remains (the customer's goal text itself and any free-text acceptance criterion) needs a semantic judgement; when
none is available the claim stays unverified and the goal stays open. A refusal never deletes or changes an observation.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from tempera.intents.completion import _status_condition

_FACT = re.compile(r"Observed (?P<method>[A-Z]+) (?P<url>\S+) returned HTTP (?P<status>\d{3}|None);"
                   r" filtered evidence sha256=(?P<digest>[0-9a-f]{64})")
_ARTIFACT = re.compile(r"Observed artifact (?P<name>\S+) page offset=\d+ sha256=(?P<digest>[0-9a-f]{64})")


@dataclass(frozen=True)
class GoalClaimJudgement:
    goal_id: int
    verdict: str                 # verified | refused | needs_semantic
    reason: str
    basis: str = "deterministic"
    unmet: tuple[str, ...] = ()
    semantic_conditions: tuple[str, ...] = ()   # what a semantic judge must still establish
    evidence: tuple[dict, ...] = ()             # the observations the claim actually rests on
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {key: list(value) if isinstance(value, tuple) else value for key, value in asdict(self).items()}


@dataclass
class _Item:
    fact_id: int
    text: str
    source_intent: int | None
    objective_id: str | None
    via_finding: int | None = None
    method: str | None = None
    url: str | None = None
    status_code: int | None = None
    digest: str | None = None
    extra: dict = field(default_factory=dict)

    def observation(self) -> dict:
        return {"fact_id": self.fact_id, "via_finding": self.via_finding, "method": self.method, "url": self.url,
                "status_code": self.status_code, "evidence_sha256": self.digest, "source_intent": self.source_intent,
                "objective_id": self.objective_id}


def _parse(fact: dict, source_intent, objective_id, via_finding=None) -> _Item:
    item = _Item(fact["id"], fact.get("text") or "", source_intent, objective_id, via_finding)
    match = _FACT.search(item.text)
    if match:
        item.method, item.url, item.digest = match["method"], match["url"], match["digest"]
        item.status_code = int(match["status"]) if match["status"].isdigit() else None
    elif (artifact := _ARTIFACT.search(item.text)):
        item.url, item.digest = f"artifact:{artifact['name']}", artifact["digest"]
    return item


def claim_evidence(state: dict, evidence_id: int) -> list[_Item]:
    """The observations a claim rests on. A fact stands for itself; a finding stands for the facts its intent yielded."""
    facts = {f["id"]: f for f in state.get("facts", ()) if f.get("state") == "confirmed"}
    findings = {f["id"] for f in state.get("findings", ()) if f.get("state") == "confirmed"}
    yielded_by = {}
    for edge in state.get("edges", ()):
        if edge.get("relation") == "yields":
            yielded_by[edge["target"]] = edge["source"]
    intents = {i["id"]: i for i in state.get("intents", ())}

    def objective_of(intent_node):
        intent = intents.get(intent_node) or {}
        return intent.get("objective_id")

    if evidence_id in facts:
        source = yielded_by.get(evidence_id)
        return [_parse(facts[evidence_id], source, objective_of(source))]
    if evidence_id in findings:
        source = yielded_by.get(evidence_id)
        return [_parse(facts[f], source, objective_of(source), via_finding=evidence_id)
                for f, s in yielded_by.items() if s == source and f in facts]
    return []


def judge_goal_claim(state: dict, goal_id: int, evidence_id: int) -> GoalClaimJudgement:
    goal = next((g for g in state.get("goals", ()) if g["id"] == goal_id), None)
    if goal is None or goal.get("state") != "open":
        return GoalClaimJudgement(goal_id, "refused", "goal_not_open")
    objective = next((o for o in state.get("objectives", ()) if o.get("goal_id") == goal_id), None) or {}
    items = claim_evidence(state, evidence_id)
    observations = tuple(item.observation() for item in items)
    if not items:
        return GoalClaimJudgement(goal_id, "refused", "no_observation_behind_the_cited_evidence")
    notes = []
    if any(item.via_finding for item in items):
        notes.append("a cited finding was replaced by the observations behind it; the finding text is interpretation")
    gaps = list(objective.get("gaps") or ())
    if gaps:
        return GoalClaimJudgement(goal_id, "refused", "coverage_gaps", unmet=tuple(f"coverage:{g}" for g in gaps),
                                  evidence=observations, notes=tuple(notes))
    own = objective.get("objective_id")
    foreign = sorted({item.objective_id for item in items if item.objective_id and own and item.objective_id != own})
    if foreign:
        return GoalClaimJudgement(goal_id, "refused", "evidence_from_another_objective",
                                  unmet=tuple(f"objective:{o}" for o in foreign), evidence=observations,
                                  notes=tuple(notes))
    status_view = [{"status_code": item.status_code, "evidence_sha256": item.digest} for item in items]
    unmet, free_text = [], []
    for condition in objective.get("completion_conditions") or ():
        verdict = _status_condition(condition, status_view)
        if verdict is None:
            free_text.append(condition)
        elif not verdict:
            unmet.append(f"completion_condition:{condition}")
    if unmet:
        return GoalClaimJudgement(goal_id, "refused", "completion_conditions_not_met", unmet=tuple(unmet),
                                  evidence=observations, notes=tuple(notes))
    coverage = objective.get("coverage") or ()
    if coverage and not free_text:
        # Every agreed item was inspected and credited by the independent coverage judge, and nothing else was agreed:
        # the agreed assessment is complete whether or not it found a weakness.
        return GoalClaimJudgement(goal_id, "verified", "agreed_coverage_complete", evidence=observations,
                                  notes=tuple(notes))
    # The goal text (and any free-text criterion) is what was agreed; whether these observations establish it is a
    # question of meaning, not of ids.
    return GoalClaimJudgement(goal_id, "needs_semantic", "goal_requires_judgement",
                              semantic_conditions=(goal.get("text") or "", *free_text), evidence=observations,
                              notes=tuple(notes))
