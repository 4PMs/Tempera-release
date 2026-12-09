import json
import sqlite3
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


def test_local_live_status_exposes_effective_limits_and_goal_state():
    from apps.console.backend.runs.local_orchestrator import LocalOrchestrator

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        orchestrator = LocalOrchestrator(Path(tmp) / "runs", Path(tmp) / "keys")
        root = Path(tmp) / "runs" / ("a" * 32)
        agent = root / "agent" / "runs" / "session"
        agent.mkdir(parents=True)
        now = time.time()
        started = datetime.fromtimestamp(now - 12, timezone.utc).isoformat()
        (root / "config.json").write_text(json.dumps({"scenario": "mock", "model": "mock"}), encoding="utf-8")
        (root / "agent-config.json").write_text(json.dumps({
            "runtime": {"max_run_seconds": 120, "max_steps": 20},
            "effective_configuration": {"runtime": {"max_run_seconds": 120, "max_steps": 20}},
            "run_token_budget": 500,
        }), encoding="utf-8")
        (root / "status.json").write_text(json.dumps({
            "run_id": root.name, "state": "running", "started_at": started, "updated_at": started,
            "agent": {"current_step": 4, "max_steps": 20},
            "live": {
                "current_intents": [{"intent_id": "check-login", "state": "running"}],
                "blockers": [{"intent_id": "delete-test", "state": "blocked", "reason": "roe_blocked"}],
                "next_intents": [{"intent_id": "check-admin", "state": "open"}],
            },
        }), encoding="utf-8")
        (agent / "usage.json").write_text(json.dumps({"total_tokens": 37, "calls": [{"total_tokens": 37}]}), encoding="utf-8")
        with sqlite3.connect(agent / "tasks.sqlite3") as db:
            db.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, timeout_seconds INTEGER, first_run_at REAL, deadline_at REAL)")
            db.execute("CREATE TABLE nodes (kind TEXT, state TEXT)")
            db.execute("INSERT INTO tasks VALUES (1, 120, ?, ?)", (now - 12, now + 108))
            db.executemany("INSERT INTO nodes VALUES ('goal', ?)", [("open",), ("met",)])
            db.commit()

        status = orchestrator.status(root.name)["runs"][0]

        assert status["max_run_seconds"] == 120
        assert 100 <= status["remaining_sec"] <= 110
        assert status["elapsed_sec"] >= 12
        assert status["token_budget"] == 500
        assert status["tokens_used"] == 37
        assert status["step"] == 4 and status["max_steps"] == 20
        assert status["goal_status"] == "in_progress"
        assert status["open_goals"] == 1
        live = status["live"]
        assert live["current_intents"][0]["intent_id"] == "check-login"
        assert live["blockers"][0]["reason"] == "roe_blocked"
        assert live["next_intents"][0]["intent_id"] == "check-admin"
