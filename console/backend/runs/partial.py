"""Recover observations from the durable live agent stream after an interrupted Run."""

from __future__ import annotations

from contextlib import closing
import json
import sqlite3
from pathlib import Path


def read_progress(root: Path) -> dict:
    path = root / "agent" / "events.jsonl"
    if not path.is_file():
        return {}
    actions: dict[str, dict] = {}
    facts: dict[int, str] = {}
    leads: dict[int, str] = {}
    findings: list[dict] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    for line in lines:
        try:
            event = json.loads(line)
        except (TypeError, ValueError):
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("event")
        group = event.get("agent_group")
        if kind == "tool_call" and isinstance(event.get("action"), dict):
            action = event["action"]
            key = action.get("action_key")
            if isinstance(key, str) and key:
                actions[key] = action
        elif kind == "finding" and isinstance(event.get("finding"), dict):
            findings.append(event["finding"])
        elif kind == "message" and isinstance(event.get("node_id"), int):
            content = event.get("content")
            if not isinstance(content, str):
                continue
            if group == "penetration-testing":
                facts[event["node_id"]] = content
            elif group == "auto":
                leads[event["node_id"]] = content
    for database in sorted((root / "agent" / "runs").glob("*/tasks.sqlite3")):
        try:
            with closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=0.2)) as db:
                rows = db.execute(
                    "SELECT name, severity, summary, cwe_id FROM finding_records "
                    "WHERE status='confirmed' ORDER BY id"
                ).fetchall()
        except sqlite3.Error:
            continue
        for name, severity, summary, cwe_id in rows:
            finding = {"name": name, "severity": severity, "summary": summary, "cwe_id": cwe_id}
            if not any(isinstance(item, dict) and
                       (item.get("name") or item.get("title"), item.get("summary"), item.get("cwe_id"))
                       == (name, summary, cwe_id) for item in findings):
                findings.append(finding)
    usage = {}
    usage_files = list((root / "agent" / "runs").glob("*/usage.json"))
    if usage_files:
        try:
            usage = json.loads(max(usage_files, key=lambda p: p.stat().st_mtime_ns).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return {
        "actions": list(actions.values()),
        "facts": list(facts.values()),
        "findings": findings,
        "pending_intents": list(leads.values()),
        "usage": usage if isinstance(usage, dict) else {},
    }
