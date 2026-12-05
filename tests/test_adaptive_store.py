import json
import tempfile
import unittest
from pathlib import Path

from tempera.agent.coordination import IntentRequest
from tempera.db.tasks import TaskStore
from tempera.intents.scheduling import action_signature, score_intent


def http(url, method="GET"):
    body = {"kind": "http_get", "url": url, "purpose": "check"}
    if method != "GET":
        body["method"] = method
    return json.dumps(body, sort_keys=True)


class StoreCase(unittest.TestCase):
    goals = ["assess the site"]
    objectives = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = TaskStore(Path(self.temp.name) / "tasks.sqlite3")
        self.task_id = self.store.create("assessment", "assess")
        self.store.admit(self.task_id, ready=True)
        self.store.bootstrap(self.task_id, goals=self.goals, objectives=self.objectives)

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, *intents):
        return self.store.apply_plan(self.task_id, observed_worker_revision=0, intents=intents)


class ObjectiveLedgerTests(StoreCase):
    goals = ["headers reviewed", "admin surface reviewed"]
    objectives = [
        {"coverage": ["security-headers", "cookies"], "asset_scope": ["https://t.example/"]},
        {"coverage": ["admin-login"]},
    ]

    def test_objectives_get_ids_and_gaps(self):
        objectives = self.store.show(self.task_id)["objectives"]
        self.assertEqual([o["objective_id"] for o in objectives],
                         [f"obj-{self.task_id}-1", f"obj-{self.task_id}-2"])
        self.assertEqual(objectives[0]["gaps"], ["security-headers", "cookies"])
        self.assertEqual(objectives[0]["asset_scope"], ["https://t.example/"])

    def test_intent_must_name_a_known_objective_and_coverage_item(self):
        with self.assertRaisesRegex(ValueError, "unknown objective_id"):
            self.plan(IntentRequest("x", intent_id="x", objective_id="obj-9-9"))
        created = self.plan(IntentRequest("x", intent_id="x", objective_id=f"obj-{self.task_id}-1", covers=("nope",)))
        self.assertEqual(len(created), 1)
        self.assertEqual(self.store.show(self.task_id)["intents"][0]["covers"], [])
        with self.assertRaisesRegex(ValueError, "names no objective_id"):
            self.plan(IntentRequest("x", intent_id="x", covers=("cookies",)))

    def test_intent_done_covers_items_but_objective_needs_all_of_them(self):
        o1 = f"obj-{self.task_id}-1"
        self.plan(
            IntentRequest(http("https://t.example/a"), intent_id="h", objective_id=o1, covers=("security-headers",)),
            IntentRequest(http("https://t.example/b"), intent_id="c", objective_id=o1, covers=("cookies",)),
        )
        first = self.store.claim_next(self.task_id, "w1")
        self.store.apply_worker_result(self.task_id, first["id"], "w1", facts=("seen",), evidence_refs=("a" * 64,))
        state = self.store.show(self.task_id)
        objective = state["objectives"][0]
        self.assertEqual(objective["status"], "partially_covered")
        self.assertEqual(len(objective["gaps"]), 1)
        self.assertEqual(state["goals"][0]["state"], "open")      # one intent done != objective met
        second = self.store.claim_next(self.task_id, "w1")
        self.store.apply_worker_result(self.task_id, second["id"], "w1", facts=("seen2",), evidence_refs=("b" * 64,))
        objective = self.store.show(self.task_id)["objectives"][0]
        self.assertEqual(objective["gaps"], [])
        self.assertEqual(objective["status"], "met")               # no extra completion conditions: met by coverage
        self.assertEqual(sorted(objective["evidence_refs"]), ["a" * 64, "b" * 64])

    def test_customer_assessment_state_is_independent_from_intent_execution(self):
        """One completed intent is a partial assessment, never an automatic goal success."""
        o1 = f"obj-{self.task_id}-1"
        self.plan(IntentRequest(http("https://t.example/a"), intent_id="h", objective_id=o1,
                                covers=("security-headers",)))
        intent = self.store.claim_next(self.task_id, "w1")
        self.store.apply_worker_result(self.task_id, intent["id"], "w1", facts=("seen",), evidence_refs=("a" * 64,))
        state = self.store.show(self.task_id)
        self.assertEqual(state["intents"][0]["state"], "done")
        self.assertEqual(state["objectives"][0]["assessment_state"], "partially_met")
        self.assertEqual(state["goals"][0]["assessment_state"], "partially_met")
        self.assertFalse(all(goal["state"] == "met" for goal in state["goals"]))

    def test_planner_proof_cannot_meet_an_objective_with_gaps(self):
        self.plan(IntentRequest(http("https://t.example/a"), intent_id="h"))
        item = self.store.claim_next(self.task_id, "w1")
        created = self.store.apply_worker_result(self.task_id, item["id"], "w1", facts=("seen",))
        goal_id = self.store.show(self.task_id)["goals"][0]["id"]
        self.store.apply_plan(self.task_id, observed_worker_revision=1, proofs=((goal_id, created[0]),))
        self.assertEqual(self.store.show(self.task_id)["goals"][0]["state"], "open")


class SchedulerTests(StoreCase):
    goals = ["g"]
    objectives = [{"coverage": ["a", "b"]}]

    def test_coverage_gain_outranks_a_higher_planner_priority(self):
        o = f"obj-{self.task_id}-1"
        self.plan(
            IntentRequest(http("https://t.example/hint"), priority=9, intent_id="hinted"),
            IntentRequest(http("https://t.example/gap"), priority=0, intent_id="gap", objective_id=o,
                          covers=("a", "b")),
        )
        claimed = self.store.claim_next(self.task_id, "w1")
        self.assertEqual(claimed["intent_id"], "gap")
        self.assertIn("coverage_gain=2", claimed["schedule"]["rationale"])
        decision = self.store.show(self.task_id)["scheduling"][-1]
        self.assertEqual(decision["detail"]["intent_id"], "gap")
        self.assertEqual(len(decision["detail"]["considered"]), 2)

    def test_duplicate_of_a_finished_action_is_ranked_below_new_work(self):
        self.plan(IntentRequest(http("https://t.example/x"), intent_id="first"))
        first = self.store.claim_next(self.task_id, "w1")
        self.store.apply_worker_result(self.task_id, first["id"], "w1", facts=("f",))
        self.store.apply_plan(self.task_id, observed_worker_revision=1, intents=(
            IntentRequest(http("https://t.example/x"), priority=5, intent_id="again"),
            IntentRequest(http("https://t.example/y"), priority=0, intent_id="new"),
        ))
        self.assertEqual(self.store.claim_next(self.task_id, "w1")["intent_id"], "new")

    def test_dependencies_and_roe_are_hard_constraints_not_score(self):
        self.plan(
            IntentRequest(http("https://t.example/a"), priority=0, intent_id="a"),
            IntentRequest(http("https://t.example/b"), priority=10, intent_id="b", depends_on=("a",)),
            IntentRequest(http("https://out.example/c"), priority=10, intent_id="c"),
        )
        claimed = self.store.claim_next(
            self.task_id, "w1", eligible=lambda i: "out_of_scope" if "out.example" in i["text"] else None)
        self.assertEqual(claimed["intent_id"], "a")
        state = {i["intent_id"]: i for i in self.store.show(self.task_id)["intents"]}
        self.assertEqual(state["c"]["state"], "blocked")
        self.assertEqual(state["c"]["status_reason"], "roe_blocked:out_of_scope")
        self.assertEqual(state["b"]["state"], "open")

    def test_score_components_are_explicit(self):
        score = score_intent({"text": http("https://t.example/", "HEAD"), "priority": 2, "required_evidence": ["e"]},
                             objectives={}, seen_signatures=set(), failed_attempts={})
        raw = {c.name: c.raw for c in score.components}
        self.assertEqual(raw["cost"], 0.5)
        self.assertEqual(raw["planner_priority"], 2.0)
        self.assertEqual(action_signature(http("https://T.example/")), "GET https://t.example/")
        self.assertEqual(action_signature(http("https://t.example/api/")), "GET https://t.example/api")
        generic = json.dumps({"kind": "http_request", "method": "PUT", "url": "https://t.example/api/",
                              "body_kind": "json", "body": {"x": 1}}, sort_keys=True)
        self.assertIn("PUT https://t.example/api body_sha256=", action_signature(generic))


class ResourceLeaseTests(StoreCase):
    def _two(self, a=("session:admin",), b=("session:admin",)):
        self.plan(
            IntentRequest(http("https://t.example/a"), intent_id="a", resource_constraints=a),
            IntentRequest(http("https://t.example/b"), intent_id="b", resource_constraints=b),
        )

    def test_conflicting_intents_are_never_assigned_together(self):
        self._two()
        first = self.store.claim_next(self.task_id, "w1")
        self.assertIsNone(self.store.claim_next(self.task_id, "w2"))
        waiting = [i for i in self.store.show(self.task_id)["intents"] if i["state"] == "open"][0]
        self.assertTrue(waiting["status_reason"].startswith("resource_conflict:session:admin"))
        self.store.apply_worker_result(self.task_id, first["id"], "w1", facts=("f",))
        self.assertEqual(self.store.show(self.task_id)["resource_leases"], [])
        self.assertIsNotNone(self.store.claim_next(self.task_id, "w2"))

    def test_independent_resources_run_in_parallel(self):
        self._two(a=("session:a",), b=("session:b",))
        self.assertIsNotNone(self.store.claim_next(self.task_id, "w1"))
        self.assertIsNotNone(self.store.claim_next(self.task_id, "w2"))

    def test_lease_is_kept_when_an_action_may_be_in_flight(self):
        self._two()
        first = self.store.claim_next(self.task_id, "w1")
        self.assertTrue(self.store.reserve_action(self.task_id, first["id"], "w1", "key-1"))
        # worker crashed: the request may have reached the target
        self.store.apply_worker_result(self.task_id, first["id"], "w1", state="blocked", reason="worker_failed")
        leases = self.store.show(self.task_id)["resource_leases"]
        self.assertEqual([(x["resource"], x["state"]) for x in leases], [("session:admin", "unknown")])
        self.assertIsNone(self.store.claim_next(self.task_id, "w2"))      # not released, not re-run
        self.assertEqual(self.store.release_unknown_resources(self.task_id, reason="operator checked"), 1)
        self.assertIsNotNone(self.store.claim_next(self.task_id, "w2"))

    def test_lease_is_released_when_no_action_started(self):
        self._two()
        first = self.store.claim_next(self.task_id, "w1")
        self.store.apply_worker_result(self.task_id, first["id"], "w1", state="blocked", reason="worker_failed")
        self.assertEqual(self.store.show(self.task_id)["resource_leases"], [])

    def test_recovery_after_a_crash_does_not_free_a_doubtful_lease(self):
        self._two()
        first = self.store.claim_next(self.task_id, "w1")
        self.store.reserve_action(self.task_id, first["id"], "w1", "key-1")
        self.store.recover_running(self.task_id)
        self.assertEqual(self.store.show(self.task_id)["resource_leases"][0]["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
