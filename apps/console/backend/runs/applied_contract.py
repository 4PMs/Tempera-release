"""The contract a Run was started under, read back from the `agent-config.json` its start wrote.

That file is what the Agent runs with: the target and scope, the objectives and their Coverage, the worker, step, time and token
limits, the model and the approved RoE's snapshot. The Live Run page shows it apart from the Run's live state, so a policy that is
edited later, or an instruction sent in the middle, is never mistaken for what the Run was admitted under. No secret is read or returned.
Nothing is estimated: a field the file does not have is absent."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from console.backend.roe import contract as roe_contract


def build(root: Path) -> dict[str, Any]:
    try:
        config = json.loads((root / "agent-config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "reason": "no_agent_config"}
    if not isinstance(config, dict):
        return {"available": False, "reason": "no_agent_config"}
    goal = config.get("goal") if isinstance(config.get("goal"), dict) else {}
    runtime = config.get("runtime") if isinstance(config.get("runtime"), dict) else {}
    scope = config.get("scope") if isinstance(config.get("scope"), dict) else {}
    planner = config.get("planner") if isinstance(config.get("planner"), dict) else {}
    effective = config.get("effective_configuration") if isinstance(config.get("effective_configuration"), dict) else {}
    approval = config.get("approval") if isinstance(config.get("approval"), dict) else {}
    snapshot = config.get("roe_policy_snapshot") if isinstance(config.get("roe_policy_snapshot"), dict) else None
    roe = None
    if snapshot:
        compiled = snapshot.get("compiled_policy") if isinstance(snapshot.get("compiled_policy"), dict) else {}
        try:
            impact = roe_contract.describe_impact_policy(compiled.get("impact_policy"))
        except roe_contract.PolicyContractError:
            impact = None
        roe = {"id": snapshot.get("policy_id"), "version": snapshot.get("policy_version"), "policy_hash": snapshot.get("policy_hash"),
               "environment_id": snapshot.get("environment_id"), "impact_policy": impact,
               "effective_roe": snapshot.get("effective_roe")}
    return {
        "available": True, "source": "agent-config.json",
        "target": (config.get("target") or {}).get("url"), "environment": config.get("environment_id"),
        "scope": {"include": scope.get("operator_include_urls") or [], "exclude": scope.get("operator_exclude_urls") or [],
                  "forbidden": scope.get("operator_forbidden") or []},
        "goal": {"description": goal.get("description"), "goals": goal.get("goals") or [], "objectives": goal.get("objectives") or []},
        "runtime": {key: runtime.get(key) for key in ("max_steps", "unbounded_steps", "worker_count", "max_run_seconds")},
        "effective_configuration": effective,
        "model": {"provider": planner.get("provider"), "model": planner.get("model")},
        "budgets": {key: config.get(key) for key in ("run_token_budget", "max_tokens", "temperature", "seed")},
        "approval": {"aitl_at_start": approval.get("aitl")},
        "roe": roe,
    }
