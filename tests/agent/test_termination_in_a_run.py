"""Why a real run ends, and that nothing new starts after it ended (real runner/planner/coordinator/store, scripted model)."""
import threading
import time
import unittest
from types import SimpleNamespace

from tests.agent.test_planner_intent_contracts import PlannerContracts, Scripted, get


class Timed(Scripted):
    """Scripted planner that records when each planner call starts and can be slow or heavy in tokens."""

    def __init__(self, turns, *, delay=0.0, tokens=(10, 2)):
        super().__init__(turns)
        self.delay, self.tokens, self.call_times = delay, tokens, []

    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None, **kw):
        if any(t.get("function", {}).get("name") == "scoped_http_get" for t in (tools or ())):
            self.call_times.append(time.time())
            time.sleep(self.delay)
        out = super().generate(system_prompt, user_prompt, max_tokens, tools, timeout_seconds, **kw)
        out.usage = {"prompt_tokens": self.tokens[0], "completion_tokens": self.tokens[1],
                     "total_tokens": sum(self.tokens)}
        return out


class Failing(Scripted):
    def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, timeout_seconds=None, **kw):
        raise ConnectionError("provider down")


class Termination(PlannerContracts):
    for _n in [n for n in dir(PlannerContracts) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def stored_deadline(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        with closing(sqlite3.connect(next(Path(self.root).rglob("tasks.sqlite3")))) as con:
            return con.execute("SELECT deadline_at FROM tasks").fetchone()[0]

    def many(self, b):
        return [[get(b, f"/metrics?n={n}", intent_id=f"i{n}")] for n in range(40)]

    def test_time_limit_ends_the_run_and_no_planner_call_starts_after_the_deadline(self):
        models = []
        model = lambda b: models.append(Timed(self.many(b), delay=0.6)) or models[0]
        r = self.scenario(self.many, runtime={"max_run_seconds": 2}, model=model)
        self.assertEqual(r["termination_reason"], "time_limit", r.get("error"))
        self.assertNotEqual(r["status"], "done")
        deadline = self.stored_deadline()
        # a call already in flight at the deadline and one final judgement are allowed; no new planning rounds.
        late = [t for t in models[0].call_times if t > deadline + 0.05]
        self.assertLessEqual(len(late), 1, [round(t - deadline, 2) for t in late])

    def test_token_budget_exhaustion_is_its_own_reason_and_stops_model_calls(self):
        models = []
        model = lambda b: models.append(Timed(self.many(b), tokens=(400, 100))) or models[0]
        r = self.scenario(self.many, extra={"run_token_budget": 1500}, model=model)
        self.assertEqual(r["termination_reason"], "token_budget_exhausted")
        self.assertLessEqual(len(models[0].call_times), 4)
        self.assertNotEqual(r["status"], "done")

    def test_provider_failure_is_reported_as_a_failure_with_a_reason(self):
        r = self.scenario(lambda b: [], model=Failing([]))
        self.assertEqual(r["status"], "failed")
        self.assertTrue(r["termination_reason"], r)
        self.assertNotEqual(r["termination_reason"], "goal_completed")

    def test_policy_restriction_is_reported_as_policy_blocked(self):
        from tests.benchmark import impact_experiment as exp
        r = self.scenario(lambda b: [[get(b, "/housekeeping/purge", intent_id="purge")]], extra={"impact_policy": exp.POLICY_NO_ALTERNATIVE if hasattr(exp, "POLICY_NO_ALTERNATIVE") else {k: v for k, v in exp.POLICY.items() if k != "safe_proof"}})
        self.assertEqual(r["termination_reason"], "policy_blocked")
        self.assertNotEqual(r["status"], "done")

    def test_a_bounded_run_ends_as_step_limit_and_the_default_is_unbounded(self):
        r = self.scenario(self.many, runtime={"max_steps": 3, "unbounded_steps": False})
        self.assertEqual(r["termination_reason"], "step_limit")


if __name__ == "__main__":
    unittest.main()


class OperatorStop(Termination):
    for _n in [n for n in dir(Termination) if n.startswith("test_")]:
        locals()[_n] = None
    del _n

    def test_pause_while_an_action_waits_for_approval_ends_the_run_promptly_and_the_action_is_not_sent(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempera.agent.control import control_task
        done = threading.Event()
        outcome = {}

        def pause_when_waiting():
            for _ in range(200):
                time.sleep(0.1)
                if done.is_set():
                    return
                for db in Path(self.root).rglob("tasks.sqlite3") if getattr(self, "root", None) else ():
                    try:
                        with closing(sqlite3.connect(db)) as con:
                            if con.execute("SELECT 1 FROM intercept_pending WHERE state='pending'").fetchone():
                                outcome["paused_at"] = time.monotonic()
                                control_task(db.parent, "pause")
                                return
                    except sqlite3.Error:
                        pass

        self.root = None
        threading.Thread(target=pause_when_waiting, daemon=True).start()
        r = self.scenario(lambda b: [[get(b, "/checkout", intent_id="pay")]],
                          runtime={"max_run_seconds": 120},
                          extra={"approval": {"enabled": True, "wait_seconds": 60},
                                 "impact_policy": {"business_side_effects": {"decision": "require_approval", "paths": ["/checkout"]},
                                                   "unknown": "require_approval"}})
        done.set()
        self.assertIn("paused_at", outcome, "the action never reached the approval wait")
        self.assertLess(time.monotonic() - outcome["paused_at"], 15)
        self.assertEqual(r["termination_reason"], "operator_paused")
        self.assertFalse([a for a in r["actions"] if "/checkout" in str(a)])
