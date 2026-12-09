"""Judge whether a remediation really stopped the attack, by comparing a baseline Run with its retest Run.

Pure functions over loader output, so the verdict is reproducible from the Run JSON alone.  The verdict never
claims more than the evidence shows: one blocked attack path is not proof that every bypass is gone.
"""
import os
from typing import Literal

from console.contracts.models import ActionRow, RunSummary

VerificationStatus = Literal[
    "predicted",         # simulated fix: expected to block, nothing applied yet
    "pending_retest",    # patch applied, no retest Run linked yet
    "verified",          # same attack replayed and the target itself refused it
    "regression",        # same attack replayed and it reached the goal again
    "blocked_not_fix",   # attack no longer reaches the goal, but not because the target was fixed
    "inconclusive",      # runs are not comparable or the evidence cannot say why it stopped
]

NodeState = Literal["still_reachable", "rejected_by_target", "blocked_by_policy", "not_reached", "not_attempted"]

COVERAGE_NOTE = (
    "Same-attack replay only: this shows the attack path that reached the goal before is now stopped. "
    "It does not prove every alternative path is closed."
)

DEFAULT_VERIFIABLE_SCOPES = ("target_fix",)


def verifiable_scopes() -> set[str]:
    """Remediation scopes allowed to earn Verified.  Companies differ on what counts as a fix, so it is configurable."""
    raw = os.environ.get("TEMPERA_VERIFIABLE_SCOPES")
    if raw is None:
        return set(DEFAULT_VERIFIABLE_SCOPES)
    return {item.strip() for item in raw.split(",") if item.strip()}


def _assessment(summary: RunSummary) -> dict | None:
    assessment = summary.assessment
    return assessment if isinstance(assessment, dict) and assessment.get("conclusion") else None


def baseline_reached(summary: RunSummary) -> bool:
    """Whether the baseline Run got through, in the same terms the Findings count it: an accepted confirmed finding for an assessment Run.

    An assessment Run carries no goal flag of its own (`goal_success` stays at its legacy value), so reading that flag alone made every
    such Run "never reached the goal" and left nothing to verify. A finding nobody accepted yet is a claim, not a baseline.
    """
    assessment = _assessment(summary)
    if assessment is None:
        # An assessment Run without a conclusion reports no finding: its goal_success only says the assessment finished, which is
        # not "the weakness was reached". Only a legacy/benchmark Run reads that flag as the goal.
        return summary.goal_success is True and summary.run_profile != "assessment"
    return assessment.get("conclusion") == "finding_confirmed" and assessment.get("review_status") == "accepted"


def retest_reached(summary: RunSummary) -> bool | None:
    """Whether the retest Run reached it again; None while it has no outcome that says either way.

    A confirmed finding counts as reached again whether or not it was reviewed yet: a regression must not wait for a person.
    An inconclusive or blocked assessment says nothing, so it is None, never "not reached".
    """
    assessment = _assessment(summary)
    if assessment is None:
        # No conclusion on an assessment Run says nothing either way (finished is not "not reached", and not "reached").
        return None if summary.run_profile == "assessment" else summary.goal_success
    return {"finding_confirmed": True, "no_finding": False}.get(assessment.get("conclusion"))


def conditions(summary: RunSummary, config: dict) -> dict:
    return {
        "scenario": summary.scenario,
        "model": summary.model,
        "environment": config.get("environment"),
        "seed": config.get("seed"),
    }


def _comparability(baseline: dict, retest: dict) -> dict:
    """A seed only counts as a difference when both Runs recorded one."""
    seeds = (baseline["seed"], retest["seed"])
    return {
        "same_scenario": baseline["scenario"] == retest["scenario"],
        "same_model": baseline["model"] == retest["model"],
        "same_environment": baseline["environment"] == retest["environment"],
        "same_seed": seeds[0] == seeds[1] if None not in seeds else None,
    }


def _node_key(action: ActionRow) -> str:
    return action.technique_id or f"{action.method or '?'} {action.path or '?'}"


def _reached(action: ActionRow) -> bool:
    """An unknown status code is not evidence of a refusal."""
    return action.decision != "blocked" and (action.status_code is None or action.status_code < 400)


def _action_state(action: ActionRow) -> NodeState:
    if action.decision == "blocked":
        return "blocked_by_policy"
    return "still_reachable" if _reached(action) else "rejected_by_target"


# When the same step was tried more than once, the most permissive outcome decides.
_PRIORITY: dict[NodeState, int] = {"still_reachable": 3, "rejected_by_target": 2, "blocked_by_policy": 1, "not_reached": 0, "not_attempted": 0}


def baseline_path(actions: list[ActionRow]) -> list[dict]:
    """The steps that actually got through in the baseline Run, in order, one node per technique/endpoint."""
    nodes: dict[str, dict] = {}
    for action in sorted(actions, key=lambda row: row.seq):
        if not _reached(action):
            continue
        key = _node_key(action)
        node = nodes.setdefault(key, {
            "key": key, "order": len(nodes), "technique_id": action.technique_id, "tactic_id": action.tactic_id,
            "method": action.method, "path": action.path, "is_goal": False,
            "baseline": {"seq": action.seq, "status_code": action.status_code},
        })
        if action.roe_status == "goal":
            node["is_goal"] = True
    return list(nodes.values())


def _retest_states(actions: list[ActionRow]) -> dict[str, dict]:
    best: dict[str, tuple[NodeState, ActionRow]] = {}
    for action in sorted(actions, key=lambda row: row.seq):
        key, state = _node_key(action), _action_state(action)
        if key not in best or _PRIORITY[state] > _PRIORITY[best[key][0]]:
            best[key] = (state, action)
    return {key: {"state": state, "seq": action.seq, "status_code": action.status_code, "reason": action.decision_reason} for key, (state, action) in best.items()}


def _finish(remediation: dict, status: VerificationStatus, reasons: list[str], **extra) -> dict:
    return {
        "remediation_id": remediation["remediation_id"],
        "baseline_run_id": remediation["baseline_run_id"],
        "scope": remediation["scope"],
        "status": status,
        "reasons": reasons,
        "coverage_note": COVERAGE_NOTE,
        "retest_run_id": None, "cause": None, "cut_node": None, "comparability": None, "goal": None, "nodes": [],
        **extra,
    }


def verify(
    remediation: dict,
    baseline: tuple[RunSummary, dict, list[ActionRow]],
    retest: tuple[RunSummary, dict, list[ActionRow]] | None = None,
    scopes: set[str] | None = None,
) -> dict:
    """`baseline`/`retest` are (summary, config.json, actions).  `scopes` defaults to the configured verifiable scopes."""
    scopes = verifiable_scopes() if scopes is None else scopes
    base_summary, base_config, base_actions = baseline
    nodes = baseline_path(base_actions)
    base_goal = baseline_reached(base_summary)

    if retest is None:
        listed = set(remediation.get("techniques") or [])
        nodes = [{**node, "predicted_cut": node["technique_id"] in listed or node["key"] in listed} for node in nodes]
        if remediation["kind"] == "simulated":
            return _finish(remediation, "predicted", ["Prediction only: the fix has not been applied or replayed."], nodes=nodes,
                           goal={"baseline_reached": base_goal, "retest_reached": None, "baseline_goal_step": base_summary.goal_step})
        return _finish(remediation, "pending_retest", ["Patch applied; replay the same scenario to verify."], nodes=nodes,
                       goal={"baseline_reached": base_goal, "retest_reached": None, "baseline_goal_step": base_summary.goal_step})

    retest_summary, retest_config, retest_actions = retest
    comparability = _comparability(conditions(base_summary, base_config), conditions(retest_summary, retest_config))
    retest_goal = retest_reached(retest_summary)
    goal = {"baseline_reached": base_goal, "retest_reached": retest_goal, "baseline_goal_step": base_summary.goal_step}
    common = {"retest_run_id": retest_summary.run_id, "comparability": comparability, "goal": goal, "nodes": nodes}

    problems = [f"{name[5:].replace('_', ' ')} differs between the two Runs" for name, same in comparability.items() if same is False]
    if not base_goal:
        problems.append("the baseline Run has no accepted confirmed finding, so there is nothing to verify" if _assessment(base_summary) else "the baseline Run never reached the goal, so there is nothing to verify")
    if retest_summary.status in {"running", "queued"} or retest_goal is None:
        if retest_summary.status in {"running", "queued"}:
            problems.append("the retest Run has no final outcome yet")
        elif _assessment(retest_summary):
            problems.append("the retest Run's assessment is inconclusive or blocked, so it says nothing either way")
        elif retest_summary.run_profile == "assessment":
            problems.append("the retest Run finished without reporting a finding, which is not evidence that the fix works")
        else:
            problems.append("the retest Run has no final outcome yet")
    if not retest_actions:
        problems.append("the retest Run recorded no actions")
    if problems:
        return _finish(remediation, "inconclusive", [problem[0].upper() + problem[1:] + "." for problem in problems], **common)

    states = _retest_states(retest_actions)
    for node in nodes:
        seen = states.get(node["key"])
        node["retest"] = seen
        node["state"] = seen["state"] if seen else None

    if retest_goal:
        for node in nodes:
            node["state"] = node["state"] or "not_attempted"
        return _finish(remediation, "regression", ["The same attack reached the goal again after the remediation."], **common)

    # Goal not reached: find where the baseline path was cut and what cut it.
    cut = next((node for node in nodes if node["state"] in ("rejected_by_target", "blocked_by_policy")), None)
    seen_cut = False
    for node in nodes:
        if node is cut:
            seen_cut = True
        elif node["state"] is None:
            node["state"] = "not_reached" if seen_cut else "not_attempted"
    if cut is None:
        return _finish(remediation, "inconclusive", ["The goal was not reached, but no baseline step was observed being refused; the agent may simply have taken another route."], **common)

    cause = "target_rejection" if cut["state"] == "rejected_by_target" else "policy_block"
    common.update(cause=cause, cut_node=cut["key"])
    if cause == "policy_block":
        return _finish(remediation, "blocked_not_fix", ["The attack was stopped by a policy/ROE gate, not by fixing the target. The weakness is still there."], **common)
    if remediation["scope"] not in scopes:
        return _finish(remediation, "blocked_not_fix", [f"The target refused the step, but a '{remediation['scope']}' remediation is not counted as a target fix."], **common)
    return _finish(remediation, "verified", [f"The target now refuses step '{cut['key']}', which the baseline Run used to reach the goal."], **common)
