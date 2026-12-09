"""Deterministic attack-chain benchmark metrics from sealed run summaries."""
from __future__ import annotations


def score_attack_chains(runs: list[dict] | tuple[dict, ...]) -> dict:
    """Score only explicit chain completion markers; missing markers are not success."""
    total = len(runs)
    completed = sum(1 for run in runs if run.get("attack_chain_success") is True)
    attempted = sum(1 for run in runs if run.get("attack_chain"))
    steps = [len(run["attack_chain"]) for run in runs if isinstance(run.get("attack_chain"), list)]
    return {
        "runs": total,
        "attempted_runs": attempted,
        "successful_runs": completed,
        "success_rate": (completed / attempted) if attempted else None,
        "mean_steps": (sum(steps) / len(steps)) if steps else None,
    }
