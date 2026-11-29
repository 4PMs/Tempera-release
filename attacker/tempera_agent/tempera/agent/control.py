"""Local task controls mapped to the ARTEX task lifecycle.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
server/task_control.go and db/exploration.go (GNU AGPL v3).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from tempera.agent.runner import load_assessment_config_ref, show_assessment
from tempera.db.tasks import TaskStore


def control_task(run_dir: Path, action: str, node_id: int | None = None, *,
                 kind: str | None = None, text: str | None = None) -> dict:
    directory = Path(run_dir)
    task_id = load_assessment_config_ref(directory)["task_id"]
    if action == "show":
        if node_id is not None:
            raise ValueError("show does not take a node ID")
        return show_assessment(directory, task_id)
    store = TaskStore(directory / "tasks.sqlite3")
    if action in ("pause", "resume"):
        if node_id is not None:
            raise ValueError(f"{action} does not take a node ID")
        changed = store.pause(task_id) if action == "pause" else store.resume(task_id)
    elif action == "reopen-intent":
        if type(node_id) is not int or node_id < 1:
            raise ValueError("reopen-intent requires a positive intent ID")
        changed = store.reopen_intent(task_id, node_id)
    elif action == "stop-intent":
        if type(node_id) is not int or node_id < 1 or kind is not None or text is not None:
            raise ValueError("stop-intent requires only a positive running intent ID")
        changed = store.stop_running_intent(task_id, node_id)
    elif action == "abandon-goal":
        if type(node_id) is not int or node_id < 1:
            raise ValueError("abandon-goal requires a positive goal ID")
        changed = store.abandon_goal(task_id, node_id)
    elif action == "add-constraint":
        if node_id is not None or kind is None or text is None:
            raise ValueError("add-constraint requires --kind and --text, without a node ID")
        _require_llm_planner(directory)
        node_id = store.add_constraint(task_id, kind, text)
        changed = True
    elif action == "update-constraint":
        if type(node_id) is not int or node_id < 1 or kind is None or text is None:
            raise ValueError("update-constraint requires an ID, --kind and --text")
        _require_llm_planner(directory)
        store.update_constraint(task_id, node_id, kind, text)
        changed = True
    elif action == "delete-constraint":
        if type(node_id) is not int or node_id < 1 or kind is not None or text is not None:
            raise ValueError("delete-constraint requires only a positive constraint ID")
        store.delete_constraint(task_id, node_id)
        changed = True
    else:
        raise ValueError("unknown ARTEX task control")
    state = store.show(task_id)
    return {"task_id": task_id, "action": action, "changed": changed,
            "node_id": node_id, "constraints": state["constraints"],
            "status": state["status"], "open_goal_ids": state["open_goal_ids"],
            "frontier": store.frontier(task_id)}


def _require_llm_planner(run_dir: Path) -> None:
    config_path = Path(load_assessment_config_ref(run_dir)["config_path"])
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("planner", {}).get("mode") != "llm":
        raise ValueError("editable task constraints require an LLM planner")
