"""Read finalized local Agent reports without opening the producer's task database."""
import json

from console.contracts.models import ActionRow, RunSummary


# A Run that ended without proving its goal still ended, and its findings must be visible: step_limit (the step budget was
# reached) and waiting (the planner had nothing more to propose and no work was open; a new instruction can resume it) show as
# completed with their reason. Neither says the goal was reached: goal_success stays unset.
STATUSES = {"done": "completed", "failed": "failed", "timeout": "failed", "step_limit": "completed", "waiting": "completed"}
TERMINATION_REASONS = {"step_limit": "step_limit", "timeout": "timeout", "waiting": "waiting"}
REPORT_FILES = ("run.json", "report.json", "worker-results.json", "scenario.json", "scenario-http.json")


def read_object(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
            return {}
        value = json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError, UnicodeError):
        return {}
    return value if isinstance(value, dict) else {}


def report(root):
    metadata = read_object(root / "run.json")
    if type(metadata.get("task_id")) is not int:
        return None
    for name in REPORT_FILES[1:]:
        value = read_object(root / name)
        if value.get("task_id") != metadata["task_id"] or not isinstance(value.get("status"), str):
            continue
        items = value.get("observations") if name.startswith("scenario") else value.get("actions")
        if value["status"] in STATUSES and isinstance(items, list) and all(isinstance(item, dict) for item in items):
            findings = value.get("findings")
            limitations = value.get("limitations")
            return {
                "status": value["status"],
                "actions": items,
                "source": name,
                "findings": findings if isinstance(findings, list) else [],
                "goal_met": value.get("goal_met") if isinstance(value.get("goal_met"), bool) else None,
                "termination_reason": value.get("termination_reason") or TERMINATION_REASONS.get(value["status"]),
                "limitations": limitations if isinstance(limitations, list) else [],
            }
    return None


def published_files(root):
    refs = read_object(root / "run.json").get("artifacts")
    if not isinstance(refs, list):
        return {}
    return {ref["name"]: ref["sha256"] for ref in refs if isinstance(ref, dict)
            and ref.get("name") in ("worker-results.json", "report.json") and isinstance(ref.get("sha256"), str)}


def summary(run_id, value):
    count = len(value["actions"])
    return RunSummary(run_id=run_id, run_profile="assessment", status=STATUSES[value["status"]],
                      steps=count, attempted_actions=count,
                      termination_reason=TERMINATION_REASONS.get(value["status"]))


def events(value):
    for seq, action in enumerate(value["actions"], 1):
        key = action.get("action_key")
        yield {"seq": seq, "kind": "agent", "event": "action_attempt",
               "action_id": key if isinstance(key, str) and key else f"action-{seq}",
               "status": action.get("status"), "intent_id": action.get("intent_id"),
               "worker_id": action.get("owner"), "status_code": action.get("status_code", action.get("observed_status"))}


def actions(value):
    return [ActionRow(seq=row["seq"], action_id=row["action_id"],
                      phase=row["status"] if isinstance(row["status"], str) else None,
                      status_code=row["status_code"] if type(row["status_code"]) is int else None)
            for row in events(value)]
