"""Publish a completed local detection evaluation and its task graph together."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from tempera.db.tasks import TaskStore
from tempera_defense.defense_eval import MAX_LOG_BYTES, MAX_RULE_BYTES, evaluate

KIND = "defense_replay"
_DATABASE = "defense.sqlite3"
_FIELDS = ("rule", "target_logs", "control_logs")
_GOAL = "Evaluate the rule against the supplied target and control logs"


def _read(path: Path, limit: int, field: str) -> bytes:
    if not path.is_file():
        raise ValueError(f"{field} must point to a local file")
    with path.open("rb") as handle:
        content = handle.read(limit + 1)
    if len(content) > limit:
        raise ValueError(f"{field} exceeds the input size limit")
    return content


@dataclass(frozen=True)
class DefenseReplay:
    workspace: Path
    sources: dict
    result: dict

    @classmethod
    def load(cls, config_path: Path, config: dict) -> DefenseReplay:
        paths = (*_FIELDS, "workspace")
        if set(config) != {"kind", *paths} or config["kind"] != KIND:
            raise ValueError("Expected kind, workspace, rule, target_logs and control_logs")
        if any(not isinstance(config[key], str) or not config[key].strip() for key in paths):
            raise ValueError("Workspace, rule and log paths must be nonempty strings")
        base = config_path.resolve().parent
        rule = _read(base / config["rule"], MAX_RULE_BYTES, "rule")
        target = _read(base / config["target_logs"], MAX_LOG_BYTES, "target_logs")
        control = _read(base / config["control_logs"], MAX_LOG_BYTES - len(target), "control_logs")
        sources = {
            name: {"sha256": hashlib.sha256(data).hexdigest(), "byte_length": len(data)}
            for name, data in zip(_FIELDS, (rule, target, control), strict=True)
        }
        return cls(base / config["workspace"], sources, evaluate(rule, target, control))

    def summary(self) -> dict:
        return {
            "kind": KIND,
            "workspace": str(self.workspace),
            "engine": self.result["engine"],
            "sources": self.sources,
        }

    def run(self) -> dict:
        self.workspace.mkdir(parents=True, exist_ok=True)
        store = TaskStore(self.workspace / _DATABASE)
        key = hashlib.sha256(_json([KIND, self.result["engine"], self.sources]).encode()).hexdigest()
        with store._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS defense_replays (
                    input_key TEXT PRIMARY KEY,
                    task_id INTEGER NOT NULL UNIQUE REFERENCES tasks(id),
                    result_json TEXT NOT NULL
                )
            """)
            previous = db.execute("SELECT result_json FROM defense_replays WHERE input_key=?", (key,)).fetchone()
            if previous is not None:
                return json.loads(previous["result_json"])

            task = store._create(db, "Offline detection rule evaluation", _GOAL, ())
            exploration = store._task(db, task)["exploration_id"]
            root = store._origin(db, exploration)
            goal = store._node(db, exploration, "goal", "open", _GOAL, "system")
            intent = store._node(db, exploration, "intent", "done", _GOAL, "operator")
            fact = store._node(db, exploration, "fact", "confirmed",
                               f"Detection rule verdict: {self.result['verdict']}", "worker")
            db.executemany("INSERT INTO edges VALUES(?,?,?)", (
                (root, "spawns", goal), (root, "derived_from", intent), (intent, "yields", fact),
            ))
            db.execute("UPDATE nodes SET owner='defenseeval',completed_at=CURRENT_TIMESTAMP WHERE id=?",
                       (intent,))
            store._mark_goal_met(db, task, goal, fact)
            db.execute("UPDATE tasks SET admitted=1,bootstrapped=1 WHERE id=?", (task,))
            store._terminal(db, task, "done")
            findings = self._record_findings(db, store, task, exploration, intent)
            record = {
                "kind": KIND, "task_id": task, "status": "done", "sources": self.sources,
                "evaluation": self.result, "findings": findings,
            }
            db.execute("INSERT INTO defense_replays VALUES(?,?,?)", (key, task, _json(record)))
            return record

    def _record_findings(self, db, store, task, exploration, intent):
        if self.result["verdict"] != "fail":
            return []
        findings = []
        for dataset, outcome, name in (
            ("target", "no_match", "Expected detection did not match"),
            ("control", "match", "Control event matched the detection"),
        ):
            lines = [row["line"] for row in self.result["evaluations"]
                     if row["dataset"] == dataset and row["outcome"] == outcome]
            if not lines:
                continue
            summary = f"{len(lines)} {dataset} event(s) produced {outcome}."
            node = store._node(db, exploration, "finding", "confirmed", summary, "worker")
            db.execute("INSERT INTO edges VALUES(?,?,?)", (intent, "yields", node))
            finding = db.execute("""
                INSERT INTO finding_records(task_id,node_id,name,severity,summary)
                VALUES(?,?,?,'low',?)
            """, (task, node, name, summary)).lastrowid
            findings.append({
                "id": finding, "node_id": node, "name": name, "dataset": dataset,
                "source_sha256": self.sources[f"{dataset}_logs"]["sha256"], "lines": lines,
            })
        return findings


def show_replay(workspace: Path, task_id: int) -> dict:
    if task_id < 1 or task_id >= 2**63:
        raise ValueError("Expected a positive task ID")
    database = workspace / _DATABASE
    if not database.is_file():
        raise ValueError("No defense replay database in this workspace")
    # Read through SQLite without creating or upgrading a workspace.
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        row = db.execute("SELECT result_json FROM defense_replays WHERE task_id=?", (task_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown defense replay task")
    return json.loads(row[0])


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
