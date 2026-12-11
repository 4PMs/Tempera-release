"""A stop must end the Run it is asked about, never answer "stopping" for a Run whose process is already gone."""

import json
from pathlib import Path

from console.backend.runs.local_orchestrator import LocalOrchestrator


class EndedProcess:
    """The job's process after the agent exited: poll() reports the exit code instead of raising."""

    def poll(self):
        return 0


def make_run(runs_dir: Path, run_id: str, status: dict | None = None) -> Path:
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True)
    agents = {"run_id": run_id, "agents": [{"id": "auto", "status": "running", "event_count": 57}]}
    (run_dir / "agents.json").write_text(json.dumps(agents), encoding="utf-8")
    if status is not None:
        (run_dir / "status.json").write_text(json.dumps(status), encoding="utf-8")
    return run_dir


def test_stop_ends_a_run_whose_process_ended_but_whose_job_is_still_listed(tmp_path):
    orchestrator = LocalOrchestrator(tmp_path / "runs", tmp_path / "keys")
    run_dir = make_run(tmp_path / "runs", "ended-run", {"run_id": "ended-run", "state": "queued"})
    orchestrator._jobs["ended-run"] = {"process": EndedProcess(), "stop_requested": False}

    assert orchestrator.stop("ended-run")["status"] == "stopped"
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    result = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    assert status["state"] == "stopped"
    assert result["termination"]["reason"] == "operator_stopped"


def test_stop_ends_a_run_that_never_wrote_a_status(tmp_path):
    orchestrator = LocalOrchestrator(tmp_path / "runs", tmp_path / "keys")
    run_dir = make_run(tmp_path / "runs", "lost-run")

    assert orchestrator.stop("lost-run")["status"] == "stopped"
    assert json.loads((run_dir / "status.json").read_text(encoding="utf-8"))["state"] == "stopped"


def test_stop_reports_what_a_run_that_already_ended_recorded(tmp_path):
    orchestrator = LocalOrchestrator(tmp_path / "runs", tmp_path / "keys")
    run_dir = make_run(tmp_path / "runs", "partial-run", {"run_id": "partial-run", "state": "partial"})
    before = (run_dir / "status.json").read_text(encoding="utf-8")

    assert orchestrator.stop("partial-run")["status"] == "partial"
    assert (run_dir / "status.json").read_text(encoding="utf-8") == before
