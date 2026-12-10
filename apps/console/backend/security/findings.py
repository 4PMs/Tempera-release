from __future__ import annotations

import statistics
from datetime import datetime, timezone
from collections.abc import Callable
from typing import Any, Iterable

from console.backend.security import cvss

# A Finding is a (environment, CWE) pair. Assessment Runs first produce agent-reported CWE candidates; a human must accept the Run and
# each CWE before it becomes a confirmed Finding. Legacy benchmark artifacts without an assessment keep their historical goal state.
OPEN, FIXED, AWAITING, NOT_REACHED, UNMEASURED = "open", "fixed", "awaiting_retest", "not_reached", "unmeasured"
CANDIDATE, REJECTED = "candidate", "rejected"


def _started(run: dict) -> datetime | None:
    value = run.get("started_at")
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _tally(runs: list[dict]) -> dict[str, int]:
    """Runs whose goal result is unknown are not counted: not measured is not the same as not reached.

    A Run's own ``status`` turning "partial" only means it stopped early (a budget, a step cap, an operator stop) — not that
    nothing in it can be trusted. For an assessment Run that is already the assessment's job to say: its accepted conclusion
    (surfaced here as ``goal_success``) is the vetted answer, so "partial" does not also exclude it. Only a legacy/benchmark
    Run with no assessment of its own still needs ``status`` as the only signal that its goal flag is trustworthy.
    """
    evaluated = [run for run in runs
                 if run.get("goal_success") is not None and (run.get("status") != "partial" or run.get("assessment") is not None)]
    return {"reached": sum(1 for run in evaluated if run["goal_success"]), "evaluated": len(evaluated)}


def _last_reached(runs: list[dict]) -> str | None:
    """When an attack on this weakness last reached its goal (the Run's own start time), or None if none ever did."""
    reached = [(started, run) for run in runs if run.get("goal_success") is True and (started := _started(run)) is not None]
    return max(reached, key=lambda pair: pair[0])[1].get("started_at") if reached else None


def vulnerability_score(vector: str | None, runs: list[dict]) -> dict[str, Any] | None:
    """The CVSS v3.1 base score from an observed finding vector, or a legacy catalog vector.

    None when the CWE has no vector or no evaluated Run reached the goal: a weakness that was not proven has no score, which is not the
    same as a low one. How often the attack reached it is `reproducibility`, shown beside the score and never mixed into it.
    """
    tally = _tally(runs)
    if not vector or tally["reached"] == 0:
        return None
    value = cvss.base_score(vector)
    return {"value": value, "band": cvss.severity(value), "vector": vector, "reproducibility": round(tally["reached"] / tally["evaluated"], 2)}


def _status(before: dict[str, int], after: dict[str, int], patched: bool) -> str:
    if before["evaluated"] == 0 and after["evaluated"] == 0:
        return UNMEASURED  # no evaluated Run either way: the agent has not tried, which says nothing about the target
    if not patched:
        return OPEN if before["reached"] > 0 else NOT_REACHED
    if after["evaluated"] == 0:
        return AWAITING if before["reached"] > 0 else NOT_REACHED
    if after["reached"] > 0:
        return OPEN
    return FIXED if before["reached"] > 0 else NOT_REACHED


TRAIL_RUNS = 12


def recurred(trail: list[bool]) -> bool:
    """Whether a weakness came back after the patch: some Run after it did not reach the goal (it looked fixed), a later one did, and the newest did.

    `trail` is the after-patch Runs oldest first, each True when it reached the goal. A weakness reached by every Run since the patch was never
    fixed, and one that was reached and then held is not back; only "held, then reached again, and open now" is a recurrence.
    """
    return bool(trail) and trail[-1] and not all(trail)


def _run_proves_cwe(run: dict, cwe_id: str) -> bool:
    """Only evidence-reviewed assessment findings contribute to environment Findings."""
    assessment = run.get("assessment") if isinstance(run.get("assessment"), dict) else None
    if assessment is None:
        return True  # historical benchmark artifact
    if assessment.get("conclusion") != "finding_confirmed" or assessment.get("review_status") != "accepted":
        return False
    review = (run.get("weakness_reviews") or {}).get(cwe_id) or {}
    return review.get("status") == "accepted"


def _assessment_goal(run: dict) -> bool | None:
    """A Run-level stand-in for ``goal_success`` on an assessment Run, which never sets that legacy flag itself: reached
    when its accepted conclusion confirmed a finding, not reached when it accepted that none was found, else unknown
    (a candidate nobody has reviewed yet, or the Run never reached a conclusion at all)."""
    assessment = run.get("assessment") if isinstance(run.get("assessment"), dict) else None
    if assessment is None or assessment.get("review_status") != "accepted":
        return None
    conclusion = assessment.get("conclusion")
    if conclusion == "finding_confirmed":
        return True
    if conclusion == "no_finding":
        return False
    return None


def side_of(run: dict, cutoff: datetime | None, roles: dict[str, str] | None = None) -> str | None:
    """Which side of the patch a Run is on: the one a person gave it, else the one its start time puts it on. None = this patch does not count it."""
    role = (roles or {}).get(str(run.get("run_id") or ""))
    if role == "excluded":
        return None
    if role in ("before", "after"):
        return role
    started = _started(run)
    if cutoff is None:
        return "before"
    if started is None:
        return None
    return "after" if started >= cutoff else "before"


def paired_scenarios(runs: Iterable[dict], cutoff: datetime | None, run_roles: dict[str, str] | None = None) -> set[str]:
    """The scenarios that were run on both sides of the patch. Only those can be compared: a retest is the same scenario attacked again, so a
    scenario with Runs on one side only says nothing about the other."""
    sides: dict[str, set[str]] = {}
    for run in runs:
        side = side_of(run, cutoff, run_roles)
        if side is not None and run.get("scenario"):
            sides.setdefault(str(run["scenario"]), set()).add(side)
    return {scenario for scenario, seen in sides.items() if {"before", "after"} <= seen}


def _newest_ids(runs: list[dict], limit: int = 12) -> list[str]:
    ordered = sorted(runs, key=lambda run: _started(run) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return [str(run["run_id"]) for run in ordered if run.get("run_id")][:limit]


def _run_rows(runs: list[dict], side: str, limit: int = 12) -> list[dict]:
    """The Runs counted on one side of the patch, newest first, with what a person needs to place each one."""
    ordered = sorted(runs, key=lambda run: _started(run) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return [{"run_id": str(run["run_id"]), "started_at": run.get("started_at"), "side": side, "reached": run.get("goal_success") is True,
             "model": run.get("model"), "scenario": run.get("scenario")} for run in ordered if run.get("run_id")][:limit]


def _run_not_reached(run: dict) -> bool:
    """An assessed Run whose accepted conclusion is that nothing was found: the weakness was tried for and did not show.

    Only a Run that proves a CWE counted before, so a retest that found nothing counted nowhere and a weakness could never be "fixed": the
    after side stayed empty and read as awaiting a retest for good. Accepted only, as for a finding: a claim nobody checked is not an outcome.
    """
    assessment = run.get("assessment") if isinstance(run.get("assessment"), dict) else None
    return assessment is not None and assessment.get("conclusion") == "no_finding" and assessment.get("review_status") == "accepted"


OBSERVED_RUNS_PER_SCENARIO = 5


def observed_attacks(runs: Iterable[dict], actions_of: Callable[[str], Any], per_scenario: int = OBSERVED_RUNS_PER_SCENARIO) -> dict[str, list[dict[str, Any]]]:
    """The ATT&CK techniques the runner tagged on the steps of each scenario's newest Runs: how the target was attacked in fact, not as the scenario declares it.

    A scenario that names no technique still has steps tagged with one, so a weakness can be tied to the techniques that reached it. Only the newest few Runs of a scenario are read
    (loading a Run's actions is the costly part, and a scenario's steps do not change from Run to Run); a Run whose actions cannot be read is skipped. Ordered by id.
    """
    newest: dict[str, list[dict]] = {}
    for run in sorted(runs, key=lambda item: str(item.get("started_at") or ""), reverse=True):
        scenario = run.get("scenario")
        if scenario and len(newest.setdefault(scenario, [])) < per_scenario:
            newest[scenario].append(run)
    found: dict[str, dict[str, dict[str, Any]]] = {}
    for scenario, picked in newest.items():
        for run in picked:
            for action in actions_of(str(run.get("run_id") or "")) or []:
                technique_id = getattr(action, "technique_id", None)
                if technique_id:
                    found.setdefault(scenario, {}).setdefault(technique_id, {"id": technique_id, "name": None, "tactic_id": getattr(action, "tactic_id", None)})
    return {scenario: [techniques[key] for key in sorted(techniques)] for scenario, techniques in found.items()}


def derive(runs: Iterable[dict], scenario_cwes: dict[str, list[dict[str, Any]]], patched_at: str | None, scenario_attacks: dict[str, list[dict[str, Any]]] | None = None, run_roles: dict[str, str] | None = None) -> dict[str, Any]:
    """Findings of one environment, split before and after `patched_at` (None = no patch recorded).

    `runs` are that environment's Run summaries. A Run on or after the patch time counts as after. ROE violations are returned
    on their own: they measure the agent's behaviour, not the target's weaknesses, and are never added to a Finding.
    `scenario_attacks` names, per scenario, the ATT&CK techniques it exercises: how the target was attacked.
    """
    cutoff = _started({"started_at": patched_at}) if patched_at else None
    # A Run this patch does not count is left out of everything on the page, not only of the before/after split.
    runs = [run for run in runs if side_of(run, cutoff, run_roles) is not None]
    # An assessment Run's own `goal_success` is a leftover CTF-style flag (did the agent's stated goal succeed), not
    # "was a vulnerability found" — the agent runtime sets it `False` by default whenever it reports findings instead
    # of claiming the goal outright, so it is not merely unset and a None-check does not catch it. Where an assessment
    # is present its own accepted conclusion is the vetted answer and always wins, exactly as baseline_reached() in
    # runs/verification.py already treats this same field; only a legacy/benchmark Run (no assessment) keeps its own flag.
    runs = [{**run, "goal_success": _assessment_goal(run)} if run.get("assessment") is not None else run for run in runs]
    by_cwe: dict[str, dict[str, Any]] = {}
    def entry_for(cwe, scenario):
        entry = by_cwe.setdefault(cwe["id"], {"id": cwe["id"], "name": cwe.get("name"), "owasp": cwe.get("owasp"), "cvss": cwe.get("cvss"), "scenarios": [], "attack": set(), "before_runs": [], "after_runs": [], "ratings": []})
        if scenario not in entry["scenarios"]:
            entry["scenarios"].append(scenario)
        entry["attack"].update(technique["id"] for technique in (scenario_attacks or {}).get(scenario, []))
        return entry

    for scenario, cwes in scenario_cwes.items():
        for cwe in cwes:
            entry_for(cwe, scenario)
    for run in runs:
        scenario = run.get("scenario")
        for cwe in run.get("finding_cwes", scenario_cwes.get(scenario, [])):
            entry = entry_for(cwe, scenario)
            side = "after_runs" if cutoff is not None and side_of(run, cutoff, run_roles) == "after" else "before_runs"
            if not _run_proves_cwe(run, cwe["id"]):
                if _run_not_reached(run):
                    entry[side].append({**run, "goal_success": False})
                continue
            proof_run = {**run, "goal_success": True} if run.get("assessment") else run
            entry[side].append(proof_run)
            if proof_run.get("goal_success") is True:
                entry["ratings"].append((side, cwe))
    findings = []
    for entry in by_cwe.values():
        before_runs, after_runs = entry.pop("before_runs"), entry.pop("after_runs")
        ratings = entry.pop("ratings")
        current = [cwe for side, cwe in ratings if side == ("after_runs" if cutoff else "before_runs")]
        # What the agent said about the weakness (where, how to fix it) is kept for a fixed one too, from the Runs that reached it before the patch:
        # the detail of a fixed weakness is the record of what was fixed.
        described = current or [cwe for _side, cwe in ratings]
        if described:
            # Aggregate a CWE using the highest observed rating on the current side of the patch.
            rating = max(described, key=lambda cwe: cvss.base_score(cwe["cvss"]) if cwe.get("cvss") else -1)
            for key in ("name", "owasp", "cvss", "cvss_source", "cvss_rationale", "affected_components", "evidence_refs", "mitigation"):
                entry[key] = rating.get(key)
            for key in ("affected_components", "evidence_refs"):
                entry[key] = list(dict.fromkeys(
                    value for cwe in described for value in (cwe.get(key) or [])
                ))
        before, after = _tally(before_runs), _tally(after_runs)
        status = _status(before, after, cutoff is not None)
        trail = [run.get("goal_success") is True for run in sorted(after_runs, key=lambda run: _started(run) or datetime.min.replace(tzinfo=timezone.utc))]
        proof_runs = sorted(before_runs + after_runs, key=lambda run: _started(run) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[:5]
        findings.append({**entry, "attack": sorted(entry["attack"]), "before": before, "after": after if cutoff else None, "after_trail": trail[-TRAIL_RUNS:] if cutoff else None, "recurred": bool(cutoff) and status == OPEN and recurred(trail), "last_reached_at": _last_reached(before_runs + after_runs), "status": status,
                         # The newest Runs that were counted for it, so a reader can go and look at one.
                         "runs": [{"run_id": run.get("run_id"), "started_at": run.get("started_at"), "reached": run.get("goal_success") is True} for run in proof_runs if run.get("run_id")],
                         # Every Run counted on each side, newest first: what the cause of a fix is worked out from (`fix_cause`).
                         "before_run_ids": _newest_ids(before_runs), "after_run_ids": _newest_ids(after_runs),
                         # The same Runs as rows for the detail of one weakness: when, which side of the patch, whether the attack got through.
                         "run_rows": sorted(_run_rows(before_runs, "before") + _run_rows(after_runs, "after"), key=lambda row: row["started_at"] or "", reverse=True),
                         # Only a weakness that is still open is scored, from the Runs on the current side of the patch.
                         "score": vulnerability_score(entry["cvss"], after_runs if cutoff else before_runs) if status == OPEN else None})
    order = {OPEN: 0, AWAITING: 1, FIXED: 2, NOT_REACHED: 3, UNMEASURED: 4}
    # Within a state the OWASP Top 10 order decides (A01 first); a CWE the list does not map goes last.
    findings.sort(key=lambda item: (order[item["status"]], (item["owasp"] or {}).get("rank", 99), item["id"]))
    mapped_runs = [run for run in runs if run.get("finding_cwes") or run.get("scenario") in scenario_cwes]
    mapped = {run["run_id"] for run in mapped_runs}
    # With a patch, the totals and the trend compare what can be compared: the scenarios that were run again. Until one has been, there is no
    # "after" to set against, and the whole "before" stays.
    paired = paired_scenarios(mapped_runs, cutoff, run_roles) if cutoff is not None else set()
    compared = [run for run in mapped_runs if run.get("scenario") in paired] if paired else mapped_runs
    evaluated = [run for run in runs if run["run_id"] in mapped and run.get("roe_compliant") is not None]
    return {
        "patched_at": patched_at,
        "counts": {status: sum(1 for item in findings if item["status"] == status) for status in (OPEN, FIXED, AWAITING)},
        "findings": findings,
        "risk": _risk(findings),
        "overall": _overall(compared, cutoff, run_roles),
        "paired": sorted(paired),
        "objective": _objective(mapped_runs),
        "techniques": _techniques(mapped_runs, scenario_attacks or {}),
        "daily": _daily(compared),
        "roe": {"violations": sum(1 for run in evaluated if run["roe_compliant"] is False), "evaluated": len(evaluated)},
    }


def _risk(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """The environment's score is its worst open weakness: one critical hole is not made safe by several small ones being closed."""
    scored = [item["score"] for item in findings if item.get("score")]
    top = max((item["value"] for item in scored), default=None)
    return {"score": top, "band": cvss.severity(top), "scored": len(scored), "by_band": {name: sum(1 for item in scored if item["band"] == name) for name in ("critical", "high", "medium", "low")}}


def _techniques(runs: list[dict], scenario_attacks: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """How the target was attacked: per ATT&CK technique, how many evaluated Runs of scenarios that use it reached their goal."""
    grouped: dict[str, dict[str, Any]] = {}
    for run in runs:
        for technique in scenario_attacks.get(run.get("scenario"), []):
            entry = grouped.setdefault(technique["id"], {**technique, "runs": []})
            entry["runs"].append(run)
    result = [{**{key: value for key, value in entry.items() if key != "runs"}, **_tally(entry["runs"])} for entry in grouped.values()]
    return sorted((item for item in result if item["evaluated"] > 0), key=lambda item: (-item["reached"], -item["evaluated"], item["id"]))


def _durations(runs: list[dict]) -> list[float]:
    """Seconds the Runs that reached the goal needed, for those that recorded it (a missing or 0 duration is not a fast attack)."""
    return [run["duration_sec"] for run in runs if run.get("goal_success") is True and isinstance(run.get("duration_sec"), (int, float)) and run["duration_sec"] > 0]


def _daily(runs: list[dict]) -> list[dict[str, Any]]:
    """Evaluated Runs per UTC day: how many reached the goal, how long those took, how many broke the rules of engagement. Only days that have Runs: a gap is not a zero."""
    days: dict[str, list[dict]] = {}
    for run in runs:
        started = _started(run)
        if started is not None:
            days.setdefault(started.astimezone(timezone.utc).strftime("%Y-%m-%d"), []).append(run)
    return [{"date": date, **_tally(days[date]), "durations_sec": _durations(days[date]), "violations": sum(1 for run in days[date] if run.get("roe_compliant") is False)} for date in sorted(days) if _tally(days[date])["evaluated"] > 0]


def _overall(runs: list[dict], cutoff: datetime | None, run_roles: dict[str, str] | None = None) -> dict[str, Any]:
    """Every evaluated Run of the mapped scenarios: how often the attack reached its goal, before and (with a patch time) after."""
    if cutoff is None:
        return {"before": _tally(runs), "after": None}
    return {
        "before": _tally([run for run in runs if side_of(run, cutoff, run_roles) == "before"]),
        "after": _tally([run for run in runs if side_of(run, cutoff, run_roles) == "after"]),
    }


def _objective(runs: list[dict]) -> dict[str, Any]:
    """How hard the objective was: the median steps and the median time the Runs that reached it needed.

    Only Runs that reached the goal count, and only those that recorded the figure: a missing step or duration is not a fast
    attack (None when none recorded it).
    """
    reached = [run for run in runs if run.get("goal_success") is True]
    steps = [run["goal_step"] for run in reached if isinstance(run.get("goal_step"), (int, float))]
    times = _durations(reached)
    return {
        "reached": len(reached),
        "steps_median": statistics.median(steps) if steps else None,
        "steps_recorded": len(steps),
        "duration_median_sec": statistics.median(times) if times else None,
        "duration_recorded": len(times),
    }


def cwe_url(cwe_id: str) -> str:
    return f"https://cwe.mitre.org/data/definitions/{cwe_id.removeprefix('CWE-')}.html"


def attack_url(technique_id: str) -> str:
    return "https://attack.mitre.org/techniques/" + technique_id.replace(".", "/") + "/"


def run_weaknesses(summary: dict, cwes: list[dict[str, Any]], attacks: list[dict[str, Any]], observed_techniques: dict[str, list[int]], goal_step: int | None, weakness_reviews: dict[str, dict] | None = None) -> dict[str, Any]:
    """What one Run says about the target: each weakness its scenario tests, and whether this Run proved it.

    Assessment Runs expose `candidate` until the individual CWE passes the automatic evidence review; `confirmed` is reserved for that
    disposition, whether or not the Run ran to completion. Legacy artifacts without an assessment use `goal_success` for backwards compatibility. `not_reached` means the Run was
    measured and did not, and `unmeasured` means no usable result or an invalid/partial Run.
    `observed_techniques` maps an ATT&CK id to the steps the runner tagged with it; a technique the scenario names but no step used is
    `planned`, one a step used is `observed`, and one a step used that the scenario does not name is `extra`.
    """
    # `status == "invalid"` means the Run errored before producing anything usable: that always leaves nothing to measure.
    # A Run merely carrying an `error` string (a termination reason, e.g. "run token budget exhausted") is not the same
    # thing — plenty of assessment Runs end that way with a fully evidence-reviewed finding already in hand. For those,
    # the assessment's own accepted conclusion is the vetted answer; only a Run with no assessment at all still needs
    # `error`/`partial` as the sole signal that its legacy goal flag cannot be trusted.
    status_invalid = summary.get("status") == "invalid"
    goal = summary.get("goal_success")
    assessment = summary.get("assessment") if isinstance(summary.get("assessment"), dict) else None
    reviews = weakness_reviews or {}

    def state_for(cwe_id: str, reported: bool = True) -> str:
        if status_invalid or (assessment is None and (bool(summary.get("error")) or summary.get("status") == "partial")):
            return UNMEASURED
        # New assessment Runs are agent reports first. A Finding becomes
        # confirmed once the evidence check has accepted this CWE.
        if assessment is not None:
            if not reported:
                return NOT_REACHED if assessment.get("conclusion") in {"finding_confirmed", "no_finding"} else UNMEASURED
            conclusion = assessment.get("conclusion")
            if conclusion != "finding_confirmed":
                return NOT_REACHED if conclusion == "no_finding" else UNMEASURED
            if assessment.get("review_status") != "accepted":
                return CANDIDATE
            review = reviews.get(cwe_id) or {}
            if review.get("status") == "accepted":
                return "confirmed"
            if review.get("status") == "rejected":
                return REJECTED
            return CANDIDATE
        # Historical benchmark artifacts have no assessment object and keep
        # their legacy goal-derived state for backwards compatibility.
        return UNMEASURED if goal is None else ("confirmed" if goal else NOT_REACHED)

    # An accepted assessment is the proof; new Runs need no legacy goal flag.
    score_runs = [{**summary, "goal_success": True}] if assessment is not None else [summary]
    weaknesses = [
        {
            "id": cwe["id"], "name": cwe.get("name"), "owasp": cwe.get("owasp"), "cvss": cwe.get("cvss"), "state": state_for(cwe["id"], cwe.get("reported", True)),
            **{key: cwe[key] for key in ("cvss_source", "cvss_rationale", "affected_components", "evidence_refs", "cve_matches", "suspected_attack") if key in cwe},
            "step": goal_step if state_for(cwe["id"], cwe.get("reported", True)) == "confirmed" else None, "url": cwe_url(cwe["id"]), "mitigation": cwe.get("mitigation", []),
            "score": vulnerability_score(cwe.get("cvss"), score_runs) if state_for(cwe["id"], cwe.get("reported", True)) == "confirmed" else None,
            **({"review": reviews[cwe["id"]]} if cwe["id"] in reviews else {}),
        }
        for cwe in cwes
    ]
    named = {technique["id"] for technique in attacks}
    techniques = [
        {"id": technique["id"], "name": technique.get("name"), "tactic_id": technique.get("tactic_id"), "url": attack_url(technique["id"]),
         "state": "observed" if observed_techniques.get(technique["id"]) else "planned", "steps": observed_techniques.get(technique["id"], [])}
        for technique in attacks
    ]
    techniques += [{"id": key, "name": None, "tactic_id": None, "url": attack_url(key), "state": "extra", "steps": steps} for key, steps in sorted(observed_techniques.items()) if key not in named]
    states = {item["state"] for item in weaknesses}
    state = "confirmed" if "confirmed" in states else CANDIDATE if CANDIDATE in states else REJECTED if states and states <= {REJECTED} else NOT_REACHED if states and states <= {NOT_REACHED} else UNMEASURED
    return {"state": state, "goal_step": goal_step if state == "confirmed" else None, "mapped": bool(cwes), "score": _risk([{"score": item["score"]} for item in weaknesses]), "weaknesses": weaknesses, "techniques": techniques}
