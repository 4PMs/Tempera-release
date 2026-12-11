"""Real TaskCoordinator + TaskStore with scripted workers (no model, no network).

Measures what the coordinator actually does: wall-clock overlap of independent intents,
dependency gating, single assignment, and the reason a run ended.
"""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tempera.agent.runner import _append_live_observation, _persist_run_artifacts
from tempera.agent.coordination import IntentRequest, PlanResult, TaskCoordinator, WorkerResult
from tempera.db.tasks import TaskStore
from tempera.orchestration.progress import ProgressTracker, progress_marks

HOLD = 0.4


def _store(goal="assessment complete"):
    temp = tempfile.TemporaryDirectory()
    store = TaskStore(Path(temp.name) / "tasks.sqlite3")
    task_id = store.create("assessment", "complete the assessment")
    store.admit(task_id, ready=True)
    store.bootstrap(task_id, goals=[goal])
    return temp, store, task_id


class _Recorder:
    def __init__(self, hold=HOLD):
        self.hold = hold
        self.lock = threading.Lock()
        self.spans = {}      # intent_id -> (start, end)
        self.claims = []     # intent_id per call
        self.owners = {}

    def worker(self, state, intent, context):
        start = time.monotonic()
        with self.lock:
            self.claims.append(intent["intent_id"])
            self.owners[intent["intent_id"]] = context.owner
        time.sleep(self.hold)
        with self.lock:
            self.spans[intent["intent_id"]] = (start, time.monotonic())
        return WorkerResult(state="done", facts=(f"observed {intent['intent_id']}",))


class ProgressSignals(unittest.TestCase):
    def test_new_action_without_new_evidence_does_not_reset_stall_detection(self):
        base = {"objectives": [], "goals": [], "evidence_count": 1}
        first = {**base, "intents": [{"state": "done", "text": "GET /a"}]}
        second = {**base, "intents": [
            {"state": "done", "text": "GET /a"},
            {"state": "done", "text": "GET /b"},
        ]}
        self.assertEqual(progress_marks(first), progress_marks(second))
        tracker = ProgressTracker(stall_rounds=1)
        self.assertEqual(tracker.observe(first), "progress")
        self.assertEqual(tracker.observe(second), "replan")

    def test_distinct_bounded_attempt_for_named_coverage_is_progress(self):
        objective = {"coverage": [{"item": "metrics", "state": "observed"}]}
        first = {"objectives": [objective], "goals": [], "evidence_count": 1,
                 "intents": [{"state": "done", "text": json.dumps({"kind": "http_get", "url": "http://a", "purpose": "read"}), "covers": ["metrics"]}]}
        second = {**first, "intents": [*first["intents"],
                  {"state": "done", "text": json.dumps({"kind": "http_get", "url": "http://b", "purpose": "read"}), "covers": ["metrics"]}]}
        self.assertGreater(progress_marks(second)["coverage_attempts"], progress_marks(first)["coverage_attempts"])


def _fan_out_planner(names, depends=None):
    depends = depends or {}

    def planner(state):
        if state["intents"]:
            return PlanResult()
        return PlanResult(intents=tuple(
            IntentRequest(n, intent_id=n, depends_on=tuple(depends.get(n, ())),
                          required_evidence=("http_observation",)) for n in names))
    return planner


def _max_overlap(spans):
    events = sorted([(s, 1) for s, _ in spans.values()] + [(e, -1) for _, e in spans.values()])
    current = best = 0
    for _, delta in events:
        current += delta
        best = max(best, current)
    return best


class ParallelExecutionTests(unittest.TestCase):
    def _run(self, workers, names=("a", "b", "c", "d"), depends=None):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        rec = _Recorder()
        started = time.monotonic()
        status = TaskCoordinator(store, _fan_out_planner(names, depends), rec.worker).run(
            task_id, max_steps=40, worker_count=workers)
        return status, rec, time.monotonic() - started, store, task_id

    def test_worker_counts_1_2_4_overlap_as_configured(self):
        measured = {}
        for workers in (1, 2, 4):
            _, rec, elapsed, _, _ = self._run(workers)
            measured[workers] = (_max_overlap(rec.spans), round(elapsed, 2))
            self.assertEqual(sorted(rec.claims), ["a", "b", "c", "d"])
        print("worker_count -> (max concurrent intents, seconds):", measured)
        self.assertEqual(measured[1][0], 1)
        self.assertEqual(measured[2][0], 2)
        self.assertEqual(measured[4][0], 4)
        self.assertLess(measured[4][1], measured[1][1])

    def test_each_intent_is_assigned_once(self):
        _, rec, _, _, _ = self._run(4, names=tuple(f"i{n}" for n in range(12)))
        self.assertEqual(len(rec.claims), len(set(rec.claims)))

    def test_successor_never_starts_before_predecessor_ends(self):
        _, rec, _, _, _ = self._run(4, names=("a", "b", "c"), depends={"b": ["a"], "c": ["b"]})
        self.assertLessEqual(rec.spans["a"][1], rec.spans["b"][0])
        self.assertLessEqual(rec.spans["b"][1], rec.spans["c"][0])


class TerminationPathTests(unittest.TestCase):
    def test_live_observation_stream_redacts_known_session_secrets(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "worker-observations.jsonl"
        _append_live_observation(
            path,
            {"observation_id": "obs-1", "detail": "Bearer live-secret", "context": {"Authorization": "live-secret"}},
            known_secrets=("live-secret",),
        )
        stored = path.read_text(encoding="utf-8")
        self.assertNotIn("live-secret", stored)
        self.assertEqual(json.loads(stored)["observation_id"], "obs-1")

    def test_preterminal_state_still_records_execution_metrics(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        store.set_terminal(task_id, "done")

        coordinator = TaskCoordinator(store, lambda _s: PlanResult(), lambda *a: WorkerResult())
        self.assertEqual(coordinator.run(task_id, max_steps=None), "done")
        self.assertEqual(coordinator.execution_metrics["termination_reason"], "done")
        self.assertEqual(coordinator.execution_metrics["total_steps"], 0)

    def test_execution_metrics_are_persisted_with_worker_artifact(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        run_dir = Path(temp.name)
        (run_dir / "run.json").write_text(json.dumps({"artifacts": []}), encoding="utf-8")
        execution_steps = {
            "action_steps": 1,
            "planner_calls": 2,
            "total_steps": 3,
            "action_step_limit": 1,
            "planner_call_limit": 2,
            "termination_reason": "step_limit",
            "limit_kind": "actions",
        }
        result = {
            "status": "step_limit",
            "task_id": 1,
            "goal_met": False,
            "error": None,
            "actions": [],
            "facts": [],
            "findings": [],
            "open_goals": ["assessment complete"],
            "execution_steps": execution_steps,
        }

        _persist_run_artifacts(run_dir, result)

        persisted = json.loads((run_dir / "worker-results.json").read_text(encoding="utf-8"))
        self.assertEqual(persisted["execution_steps"], execution_steps)

    def test_finished_intent_alone_does_not_meet_the_goal(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        def planner(s):
            if not s["intents"]:
                return PlanResult(intents=(IntentRequest("work", intent_id="work"),))
            return PlanResult()

        def worker(_s, _i, _c):
            return WorkerResult(state="done", facts=("observed",))

        status = TaskCoordinator(store, planner, worker).run(task_id, max_steps=None)
        # A finished intent alone does not satisfy the required goal.
        self.assertNotEqual(status, "done")
        self.assertIn(status, {"no_executable_intent", "stalled", "waiting"})

    def test_no_executable_intent_is_not_success_while_goal_is_open(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        coordinator = TaskCoordinator(store, lambda s: PlanResult(), lambda *a: WorkerResult())
        status = coordinator.run(task_id, max_steps=None)
        self.assertIn(status, {"no_executable_intent", "stalled"})
        self.assertNotEqual(status, "done")
        self.assertTrue(store.show(task_id)["open_goal_ids"])
        self.assertEqual(coordinator.execution_metrics["termination_reason"], status)

    def test_planner_failure_is_reported_as_stalled(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)

        def planner(_s):
            raise RuntimeError("model unavailable")

        status = TaskCoordinator(store, planner, lambda *a: WorkerResult()).run(task_id, max_steps=None)
        self.assertEqual(status, "stalled")

    def test_step_limit_when_bounded(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        counter = {"n": 0}

        def planner(s):
            counter["n"] += 1
            return PlanResult(intents=(IntentRequest(f"w{counter['n']}", intent_id=f"w{counter['n']}"),))

        status = TaskCoordinator(store, planner, lambda *a: WorkerResult(state="done", facts=("x",))).run(
            task_id, max_steps=3)
        self.assertEqual(status, "step_limit")

    def test_planner_calls_do_not_consume_worker_action_budget(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        calls = {"planner": 0, "worker": 0}

        def planner(_state):
            calls["planner"] += 1
            return (PlanResult(intents=(IntentRequest("probe", intent_id="probe"),))
                    if calls["planner"] == 1 else PlanResult())

        def worker(_state, _intent, _context):
            calls["worker"] += 1
            return WorkerResult(state="done", facts=("observed",))

        coordinator = TaskCoordinator(store, planner, worker)
        status = coordinator.run(task_id, max_steps=1)

        self.assertEqual(status, "step_limit")
        self.assertEqual(calls, {"planner": 2, "worker": 1})
        self.assertEqual(coordinator.execution_metrics["action_steps"], 1)
        self.assertEqual(coordinator.execution_metrics["planner_calls"], 2)
        self.assertEqual(coordinator.execution_metrics["limit_kind"], "actions")


class OperatorAndRecoveryTests(unittest.TestCase):
    def test_pause_during_parallel_work_settles_started_workers_and_claims_nothing_new(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        rec = _Recorder(hold=0.5)
        names = tuple(f"i{n}" for n in range(8))
        threading.Timer(0.2, store.pause, args=(task_id,)).start()
        status = TaskCoordinator(store, _fan_out_planner(names), rec.worker).run(
            task_id, max_steps=None, worker_count=2)
        self.assertEqual(status, "paused")
        self.assertEqual(len(rec.claims), 2)          # only the two already started; nothing claimed after the pause
        states = [i["state"] for i in store.show(task_id)["intents"]]
        self.assertEqual(states.count("done"), 2)     # started work was allowed to settle, not lost
        self.assertEqual(states.count("open"), 6)
        # after resume the remaining work continues and no intent runs twice
        store.resume(task_id)
        TaskCoordinator(store, _fan_out_planner(names), rec.worker).run(task_id, max_steps=None, worker_count=2)
        self.assertEqual(len(rec.claims), len(set(rec.claims)))

    def test_stopping_one_running_intent_discards_its_late_result_and_leaves_siblings(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        rec = _Recorder(hold=0.5)

        def stop_first():
            running = [i for i in store.show(task_id)["intents"] if i["state"] == "running"]
            if running:
                store.stop_running_intent(task_id, running[0]["id"])

        threading.Timer(0.2, stop_first).start()
        TaskCoordinator(store, _fan_out_planner(("a", "b")), rec.worker).run(task_id, max_steps=None, worker_count=2)
        states = sorted(i["state"] for i in store.show(task_id)["intents"])
        self.assertEqual(states, ["done", "stopped"])
        facts = [f["text"] for f in store.show(task_id)["facts"] if f["state"] == "confirmed"]
        self.assertEqual(facts, ["observed b"])               # the stopped intent's late fact was not accepted

    def test_work_left_running_by_a_crashed_run_is_reopened_once_and_not_lost(self):
        temp, store, task_id = _store()
        self.addCleanup(temp.cleanup)
        store.apply_plan(task_id, observed_worker_revision=0, intents=(IntentRequest("w", intent_id="w"),))
        claimed = store.claim_next(task_id, "worker-1")        # the process dies here: running, no result
        self.assertEqual(store.claim_next(task_id, "worker-2"), None)
        self.assertEqual(store.recover_running(task_id), 1)
        again = store.claim_next(task_id, "worker-1")
        self.assertEqual(again["id"], claimed["id"])


if __name__ == "__main__":
    unittest.main()
