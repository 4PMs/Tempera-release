"""What an approved RoE decides about a Run before it starts, and that the decision reaches the Agent's own enforcement.

Scope: a Run that omits its URL still gets a scope (the registered environment narrowed by the RoE), a Run can narrow it but never widen
it, an exclusion beats an inclusion, and a Run whose scope cannot be decided does not start. Objectives: the RoE's testing areas are a
ceiling; a Run picks a subset, cannot add an area the RoE does not approve, and free text the contract neither approves nor rules out
needs an operator's confirmation. The assertions on the Agent side use its real ScopeGuard and TaskStore with the values the Console
wrote into the Run's config, so they cover the tool path and task admission, not only the Console's request handling."""
import json
import unittest

from fastapi.testclient import TestClient

from tempera.agent.action_boundary import ActionScope, HttpAction
from tempera.agent.coordination import IntentRequest
from tempera.db.tasks import TaskStore
from tempera.scope.scope_guard import ScopeGuard
from tests.operator_control import load_operator_console
from tests.roe.test_roe_impact_policy_page import save
from tests.roe.test_run_contract_preview import REQUEST, load_app

DOMAIN = {"selector_type": "domain", "value": "127.0.0.1", "access_level": "active_test", "include_subdomains": False}
EXCLUDED_ADMIN = {"selector_type": "url", "value": "http://127.0.0.1:9/admin", "access_level": "excluded", "include_subdomains": False}
OBJECTIVES = {"areas": ["authentication", "authorization"], "excluded": "결제 화면", "forbidden_techniques": ["sqli"]}
NO_TARGET = {key: value for key, value in REQUEST.items() if key not in ("target_url", "objectives")}


class RunAdmission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, restore = load_app(gate=False)
        cls.addClassCleanup(restore)
        cls.client = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)
        cls.client.post("/api/environments", json={"name": "shop-lab", "base_url": "127.0.0.1:9"})

    def approved(self, rules, **extra):
        row = self.client.post("/api/roe", json=save(rules, environment_id="shop-lab", **extra)).json()
        self.assertEqual(self.client.post(f"/api/roe/{row['id']}/approve", json={"approved_by": "operator"}).status_code, 200)
        return row["id"]

    def preview(self, roe_id, **request):
        return self.client.post("/api/runs/contract-preview", json={**NO_TARGET, "roe_id": roe_id, **request})

    # ---- scope -------------------------------------------------------------------------------------------------------------------

    def test_a_run_without_a_url_takes_the_environment_inside_the_approved_scope(self):
        roe = self.approved({"scope_rules": [DOMAIN, EXCLUDED_ADMIN]})
        shown = self.preview(roe)
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertIn(":9", shown.json()["target"])
        self.assertTrue(any(item.endswith("/admin") for item in shown.json()["scope"]["exclude"]), shown.json()["scope"])

    def test_a_run_cannot_widen_the_approved_scope(self):
        roe = self.approved({"scope_rules": [DOMAIN, EXCLUDED_ADMIN]})
        for extra in ({"target_url": "http://other.example.org"}, {"scope_include": ["http://other.example.org/x"]},
                      {"target_url": "http://127.0.0.1:9/admin/users"}, {"scope_include": ["/admin"]}):
            self.assertEqual(self.preview(roe, **extra).status_code, 409, extra)

    def test_a_run_can_narrow_the_approved_scope(self):
        roe = self.approved({"scope_rules": [DOMAIN, EXCLUDED_ADMIN]})
        shown = self.preview(roe, scope_include=["/app"], scope_exclude=["/app/private"])
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertTrue(shown.json()["scope"]["include"][0].endswith("/app"))

    def test_a_run_without_a_url_inherits_only_the_approved_paths(self):
        path_only = {"selector_type": "url", "value": "http://127.0.0.1:9/shop", "access_level": "active_test", "include_subdomains": False}
        shown = self.preview(self.approved({"scope_rules": [path_only]}))
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual([item.rsplit(":9", 1)[1] for item in shown.json()["scope"]["include"]], ["/shop"])

    def test_a_run_whose_scope_cannot_be_decided_does_not_start(self):
        # a RoE bound to an environment that is not registered, and a Run that names no URL
        row = self.client.post("/api/roe", json=save({"scope_rules": [DOMAIN]}, environment_id="unregistered")).json()
        self.client.post(f"/api/roe/{row['id']}/approve", json={"approved_by": "operator"})
        refused = self.client.post("/api/runs/contract-preview", json={**NO_TARGET, "roe_id": row["id"]})
        self.assertEqual(refused.status_code, 409)
        self.assertIn("cannot be decided", refused.json()["detail"])
        self.assertEqual(self.client.post("/api/runs/draft", json={**NO_TARGET, "roe_id": row["id"]}).status_code, 409)

    def test_the_agents_scope_guard_enforces_what_the_console_decided(self):
        roe = self.approved({"scope_rules": [DOMAIN, EXCLUDED_ADMIN]})
        scope = self.preview(roe, scope_include=["/app"]).json()["scope"]
        host = scope["include"][0].split("//")[1].split("/")[0]
        guard = ScopeGuard()
        runtime = ActionScope((host.split(":")[0],), ("http",), (9,), operator_include_urls=tuple(scope["include"]),
                              operator_exclude_urls=tuple(scope["exclude"]), operator_forbidden=tuple(scope["forbidden"]))

        def allowed(path, host_name=host):
            return guard.evaluate(runtime, HttpAction("GET", f"http://{host_name}{path}", "probe")).allowed

        self.assertTrue(allowed("/app/home"))                 # inside the approved scope
        self.assertFalse(allowed("/admin/users"))             # excluded by the RoE
        self.assertFalse(allowed("/billing"))                 # outside the Run's narrowed scope
        self.assertFalse(allowed("/app/home", "other.example.org:9"))   # a different host, even if it was only ever discovered

    # ---- objectives --------------------------------------------------------------------------------------------------------------

    def test_a_run_without_objectives_takes_the_approved_areas_and_its_exclusions(self):
        roe = self.approved({"scope_rules": [DOMAIN], "objective_scope": OBJECTIVES})
        shown = self.preview(roe).json()
        self.assertEqual(shown["goal"]["goals"], ["Assess Authentication", "Assess Authorization"])
        self.assertIn("결제 화면", shown["scope"]["forbidden"])
        self.assertIn("attempt SQL injection", shown["scope"]["forbidden"])

    def test_a_run_may_choose_a_subset_of_the_approved_areas(self):
        roe = self.approved({"scope_rules": [DOMAIN], "objective_scope": OBJECTIVES})
        shown = self.preview(roe, objectives=[{"goal": "Assess Authorization"}])
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual(shown.json()["goal"]["goals"], ["Assess Authorization"])

    def test_a_run_cannot_add_an_area_the_roe_does_not_approve_or_one_it_excludes(self):
        roe = self.approved({"scope_rules": [DOMAIN], "objective_scope": OBJECTIVES})
        for goal in ("Assess Input Validation", "check business logic of the order flow", "try SQL injection on the login form",
                     "inspect the 결제 화면 flow"):
            refused = self.preview(roe, objectives=[{"goal": goal}])
            self.assertEqual(refused.status_code, 409, goal)

    def test_free_text_the_roe_does_not_name_needs_an_operator_to_confirm_it(self):
        roe = self.approved({"scope_rules": [DOMAIN], "objective_scope": OBJECTIVES})
        text = "review the cookie banner copy"
        refused = self.preview(roe, objectives=[{"goal": text}])
        self.assertEqual(refused.status_code, 409)
        self.assertIn("operator must confirm", refused.json()["detail"])
        self.assertEqual(self.preview(roe, objectives=[{"goal": text}], confirmed_objectives=[text]).status_code, 200)
        # confirming does not override what the contract excludes
        banned = "run SQL injection"
        self.assertEqual(self.preview(roe, objectives=[{"goal": banned}], confirmed_objectives=[banned]).status_code, 409)

    def test_free_text_about_an_approved_area_is_accepted_without_confirmation(self):
        roe = self.approved({"scope_rules": [DOMAIN], "objective_scope": OBJECTIVES})
        self.assertEqual(self.preview(roe, objectives=[{"goal": "check password reset for weak tokens"}]).status_code, 200)

    def test_a_roe_that_names_no_areas_sets_no_ceiling(self):
        roe = self.approved({"scope_rules": [DOMAIN]})
        shown = self.preview(roe, objectives=[{"goal": "anything the operator wants"}])
        self.assertEqual(shown.status_code, 200, shown.text)

    def test_the_approved_objectives_are_what_the_agents_tasks_admit(self):
        roe = self.approved({"scope_rules": [DOMAIN], "objective_scope": OBJECTIVES})
        goal = self.preview(roe, objectives=[{"goal": "Assess Authentication"}]).json()["goal"]
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(Path(temp) / "tasks.sqlite3")
            task = store.create("assessment", "assess")
            store.admit(task, ready=True)
            store.bootstrap(task, goals=goal["goals"], objectives=[{"coverage": item["coverage"], "asset_scope": ["https://t.example/"]}
                                                                    for item in goal["objectives"]])
            shown = store.show(task)
            self.assertEqual(len(shown["objectives"]), 1)
            self.assertEqual([c["item"] for c in shown["objectives"][0]["coverage"]], ["Authentication: surface", "Authentication: evidence"])
            # an intent for an objective that was never approved is refused by the task store itself
            with self.assertRaises(ValueError):
                store.apply_plan(task, observed_worker_revision=0, intents=(
                    IntentRequest("probe billing", intent_id="x", objective_id=f"obj-{task}-2", covers=("Business Logic: surface",)),))
            # ...while a prerequisite step that belongs to no objective is not blocked
            store.apply_plan(task, observed_worker_revision=0, intents=(IntentRequest("map the login pages", intent_id="recon"),))

    # ---- rate and workers --------------------------------------------------------------------------------------------------------

    def test_the_rate_and_worker_ceilings_reach_the_run(self):
        roe = self.approved({"scope_rules": [DOMAIN], "operational_limits": {"max_requests_per_second": 5, "max_concurrency": 2}})
        runtime = self.preview(roe, parallel_workers=6, max_requests_per_second=50).json()["runtime"]
        self.assertEqual(runtime["worker_count"], 2)

    def test_the_rate_ceiling_is_what_the_run_hands_to_the_gateway(self):
        roe = self.approved({"scope_rules": [DOMAIN], "operational_limits": {"max_requests_per_second": 5}})
        for asked, expected in ((50, 5), (2, 2), (None, 5)):          # the stricter of the RoE ceiling and the Run's own value
            extra = {"max_requests_per_second": asked} if asked else {}
            run_id = self.client.post("/api/runs/draft", json={**NO_TARGET, "roe_id": roe, **extra}).json()["run_id"]
            public = json.loads((self.app.orchestrator.runs_dir / run_id / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(public["max_requests_per_second"], expected, asked)


class ApprovalAuthority(unittest.TestCase):
    """Approval needs the Console's operator-control session. The name submitted with it is only what is shown beside the approval."""

    @classmethod
    def setUpClass(cls):
        cls.app, restore = load_app(gate=True)
        cls.addClassCleanup(restore)
        cls.stranger = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.stranger.close)

    def test_a_session_without_operator_control_cannot_approve_and_is_told_so(self):
        self.assertEqual(self.stranger.get("/api/roe/approval-access").json(), {"can_approve": False})
        self.assertEqual(self.stranger.post("/api/roe/1/approve", json={"approved_by": "someone"}).status_code, 403)
        self.assertEqual(self.stranger.post("/api/roe", json=save({})).status_code, 403)


class ApprovalWithOperatorControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib
        import os
        import sys
        import tempfile
        from pathlib import Path
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        keys = ("TEMPERA_STATE", "TEMPERA_INPUT", "TEMPERA_KEYS", "TEMPERA_CONTROL_TOKEN")
        saved = {key: os.environ.get(key) for key in keys}
        cls.addClassCleanup(lambda: importlib.reload(sys.modules["console.backend.app"]))
        cls.addClassCleanup(lambda: [os.environ.__setitem__(k, v) if v is not None else os.environ.pop(k, None) for k, v in saved.items()])
        for key in keys[:3]:
            os.environ[key] = str(Path(cls.temp.name) / key.split("_")[1].lower())
        cls.app, cls.client = load_operator_console(base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)

    def test_the_operator_session_approves_and_the_record_says_how(self):
        self.assertEqual(self.client.get("/api/roe/approval-access").json(), {"can_approve": True})
        row = self.client.post("/api/roe", json=save({})).json()
        approved = self.client.post(f"/api/roe/{row['id']}/approve", json={"approved_by": "Kim, Security Lead"}).json()
        self.assertEqual((approved["status"], approved["approved_by"], approved["approved_via"]),
                         ("approved", "Kim, Security Lead", "operator_control"))


    def test_the_launcher_token_is_single_use_and_not_left_in_the_environment_for_the_agent(self):
        import os
        self.assertNotIn("TEMPERA_CONTROL_TOKEN", os.environ)      # a child process (the Agent) never inherits it
        second = TestClient(self.app.app, base_url="http://localhost")
        self.addCleanup(second.close)
        second.get("/start?control=test-only-launcher-token")        # the token was already spent by the operator's browser
        self.assertNotIn("tempera_control", second.cookies)
        self.assertEqual(second.post("/api/roe/1/approve", json={"approved_by": "agent"}).status_code, 403)


class RequiredProtectionDraft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, restore = load_app(gate=False)
        cls.addClassCleanup(restore)
        cls.client = TestClient(cls.app.app, base_url="http://localhost")
        cls.addClassCleanup(cls.client.close)

    def test_a_draft_keeps_a_protection_the_runtime_cannot_apply_yet_and_approval_and_runs_refuse_it(self):
        row = self.client.post("/api/roe", json=save({"required_protections": ["system_changes"]}))
        self.assertEqual(row.status_code, 200, row.text)
        self.assertEqual(self.client.get("/api/roe").json()[0]["rules"]["required_protections"], ["system_changes"])
        self.assertEqual(self.client.put(f"/api/roe/{row.json()['id']}", json=save({"required_protections": ["system_changes"]})).status_code, 200)
        refused = self.client.post(f"/api/roe/{row.json()['id']}/approve", json={"approved_by": "operator"})
        self.assertEqual(refused.status_code, 409)
        self.assertIn("system_changes", refused.json()["detail"])
        draft_run = self.client.post("/api/runs/contract-preview", json={**REQUEST, "roe_id": row.json()["id"]})
        self.assertEqual(draft_run.status_code, 409)

    def test_an_unknown_category_is_still_refused_when_saving(self):
        self.assertEqual(self.client.post("/api/roe", json=save({"required_protections": ["nonsense"]})).status_code, 422)


if __name__ == "__main__":
    unittest.main()
