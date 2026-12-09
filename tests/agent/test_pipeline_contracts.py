"""Data-contract regressions found by the OWASP BenchmarkJava pilot (34 Runs, f1ad073).

Each test pins one place where two existing parts disagreed. None adds a rule: a claim that is well formed is still checked
against the stored response, and independence still comes only from a manifest the Gateway sealed for this Run.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tempera.evidence.gateway_correlation import _normalize_url_for_comparison, correlate_gateway_events  # noqa: E402
from tempera.verification.claims import CLAIM_PARAMETER, claim_parameter_errors  # noqa: E402
from tempera.verification.post_run import RESULT_FILE, SOURCE_FILE, _declared_actions, verify_run_with_gateway  # noqa: E402
from tests.gateway.test_gateway_seal import ACTION, native_event, seal_export  # noqa: E402
from tests.verification.test_post_run_verification import ENDPOINT, METRICS, PostRun  # noqa: E402

SQL_ERROR = b"HTTP 500 org.springframework.jdbc.BadSqlGrammarException: bad SQL grammar [SELECT ... PASSWORD=''']"


class ClaimParameterContract(unittest.TestCase):
    """Producer (Planner report_finding) and consumer (RuleBasedVerifier) read one table."""

    def test_the_table_names_what_the_verifier_reads(self):
        self.assertEqual(CLAIM_PARAMETER, {"http_status": "status_code", "http_body_contains": "marker",
                                           "exposure_signature": "signature"})

    def test_the_names_the_agent_actually_used_in_the_pilot_are_refused_when_claimed(self):
        # Observed in the 34 stored Runs: value / text / substring / signature / status / nothing.
        for params in ({"value": "bad SQL grammar"}, {"text": "created."}, {"substring": "<test-marker-1>"},
                       {"signature": "BenchmarkTest01862"}, {}):
            self.assertIsNotNone(claim_parameter_errors("http_body_contains", params), params)
        self.assertIsNotNone(claim_parameter_errors("http_status", {"status": "500"}))

    def test_a_well_formed_claim_is_accepted_but_not_thereby_verified(self):
        self.assertIsNone(claim_parameter_errors("http_body_contains", {"marker": "bad SQL grammar"}))
        self.assertIsNone(claim_parameter_errors("http_status", {"status_code": "500"}))
        self.assertIsNotNone(claim_parameter_errors("http_status", {"status_code": "five hundred"}))
        self.assertIsNotNone(claim_parameter_errors("http_body_contains", {"marker": "  "}))
        self.assertIsNotNone(claim_parameter_errors("no_such_type", {"marker": "x"}))

    def test_the_planner_validates_with_the_same_table(self):
        from tempera.agents.strategy import planner
        schema = next(tool for tool in planner._TOOLS if tool["function"]["name"] == "report_finding")
        text = json.dumps(schema)
        for key in CLAIM_PARAMETER.values():
            self.assertIn(key, text)
        self.assertTrue(hasattr(planner, "claim_parameter_errors"))


class PostRunContracts(unittest.TestCase):
    def setUp(self):
        self.h = PostRun("setUp")
        self.h.setUp()

    def tearDown(self):
        self.h.doCleanups()

    def verdict(self, *, claim, body=SQL_ERROR):
        self.h.make_run(body, claim=claim)
        _doc, verdict = self.h.result(self.h.seal())
        return verdict

    def test_a_correct_marker_present_in_the_stored_body_is_verified_with_independent_evidence(self):
        verdict = self.verdict(claim={"claim_type": "http_body_contains", "evidence_refs": [], "parameters": {"marker": "bad SQL grammar"}})
        self.assertEqual((verdict["verdict"], verdict["evidence_provenance"], verdict["evidence_correlation"]),
                         ("verified", "independent_confirmed", "matched"))

    def test_a_correctly_named_marker_that_the_evidence_does_not_contain_is_refuted_not_verified(self):
        verdict = self.verdict(claim={"claim_type": "http_body_contains", "evidence_refs": [], "parameters": {"marker": "ORA-00933"}})
        self.assertEqual(verdict["verdict"], "refuted")

    def test_the_pilot_claim_with_the_wrong_name_stays_inconclusive_and_says_why(self):
        verdict = self.verdict(claim={"claim_type": "http_body_contains", "evidence_refs": [], "parameters": {"value": "bad SQL grammar"}})
        self.assertEqual(verdict["verdict"], "inconclusive")
        self.assertIn("http_body_contains claim requires marker", verdict["reasons"])
        self.assertEqual(verdict["evidence_provenance"], "independent_confirmed")  # the evidence side is not what was missing

    def test_the_post_run_record_keeps_the_cwe_the_agent_reported(self):
        self.h.make_run(SQL_ERROR, claim={"claim_type": "http_body_contains", "evidence_refs": [], "parameters": {"marker": "bad SQL"}})
        path = self.h.run_dir / SOURCE_FILE
        shadow = json.loads(path.read_text(encoding="utf-8"))
        shadow["results"][0]["finding"]["cwe_id"] = "CWE-89"      # what the runner now records
        path.write_text(json.dumps(shadow), encoding="utf-8")
        _doc, verdict = self.h.result(self.h.seal())
        self.assertEqual(verdict["cwe_id"], "CWE-89")

    def test_a_run_recorded_before_the_fix_recovers_the_cwe_from_its_in_run_verdict(self):
        self.h.make_run(SQL_ERROR, claim={"claim_type": "http_body_contains", "evidence_refs": [], "parameters": {"marker": "bad SQL"}})
        path = self.h.run_dir / SOURCE_FILE
        shadow = json.loads(path.read_text(encoding="utf-8"))
        self.assertNotIn("cwe_id", shadow["results"][0]["finding"])
        shadow["results"][0]["verdict"] = {"verdict": "inconclusive", "cwe_id": "CWE-89"}
        path.write_text(json.dumps(shadow), encoding="utf-8")
        _doc, verdict = self.h.result(self.h.seal())
        self.assertEqual(verdict["cwe_id"], "CWE-89")

    def test_a_head_request_is_declared_as_head_and_matches_the_gateway_observation(self):
        self.h.make_run(METRICS)
        from tempera.db.tasks import TaskStore
        with TaskStore(self.h.run_dir / "tasks.sqlite3")._connect() as db:
            db.execute("UPDATE nodes SET text=? WHERE kind='intent'",
                       (json.dumps({"kind": "http_get", "method": "HEAD", "url": "http://127.0.0.1:18082/metrics"}),))
        session = self.h.root / "gw" / self.h.run_id
        session.mkdir(parents=True)
        event = native_event(0, "/metrics", run_id=self.h.run_id)
        event["attributes"]["method"] = "HEAD"
        (session / "events.jsonl").write_text(json.dumps(event) + "\n")
        (session / "status.json").write_text(json.dumps({"run_id": self.h.run_id, "state": "stopped", "event_count": 1}))
        sys.modules["tempera_gateway_seal"].seal_export(session, self.h.root / "export")
        document = verify_run_with_gateway(self.h.run_dir, self.h.root / "export")
        self.assertEqual(document["correlation"]["matches"][0]["declared_method"], "HEAD")
        self.assertEqual(document["correlation"]["matches"][0]["match_status"], "matched")

    def test_an_explicit_options_request_is_declared_as_options_and_matches_the_gateway_observation(self):
        self.h.make_run(METRICS)
        from tempera.db.tasks import TaskStore
        with TaskStore(self.h.run_dir / "tasks.sqlite3")._connect() as db:
            db.execute("UPDATE nodes SET text=? WHERE kind='intent'",
                       (json.dumps({"kind": "http_request", "method": "OPTIONS",
                                    "url": "http://127.0.0.1:18082/metrics"}),))
        session = self.h.root / "gw" / self.h.run_id
        session.mkdir(parents=True)
        event = native_event(0, "/metrics", run_id=self.h.run_id)
        event["attributes"]["method"] = "OPTIONS"
        (session / "events.jsonl").write_text(json.dumps(event) + "\n")
        (session / "status.json").write_text(json.dumps({"run_id": self.h.run_id, "state": "stopped", "event_count": 1}))
        sys.modules["tempera_gateway_seal"].seal_export(session, self.h.root / "export")
        document = verify_run_with_gateway(self.h.run_dir, self.h.root / "export")
        self.assertEqual(document["correlation"]["matches"][0]["declared_method"], "OPTIONS")
        self.assertEqual(document["correlation"]["matches"][0]["match_status"], "matched")

    def test_all_standard_http_methods_are_preserved_and_match_gateway_events(self):
        self.h.make_run(METRICS)
        from tempera.db.tasks import TaskStore
        methods = ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE")
        with TaskStore(self.h.run_dir / "tasks.sqlite3")._connect() as db:
            task_id = db.execute("SELECT id FROM tasks LIMIT 1").fetchone()[0]
            exploration = db.execute("SELECT exploration_id FROM tasks WHERE id=?", (task_id,)).fetchone()[0]
            first_intent = db.execute("SELECT id FROM nodes WHERE kind='intent' LIMIT 1").fetchone()[0]
            for index, method in enumerate(methods, start=1):
                intent = {"kind": "http_request", "method": method, "url": "http://127.0.0.1:18082/metrics"}
                if index == 1:
                    intent_id = first_intent
                    db.execute("UPDATE nodes SET text=? WHERE id=?", (json.dumps(intent), intent_id))
                    db.execute("UPDATE traffic_captures SET action_id=? WHERE id=1", (f"action-method-{index}",))
                else:
                    intent_id = db.execute(
                        "INSERT INTO nodes(exploration_id,kind,state,text,origin) VALUES(?,'intent','done',?,'planner')",
                        (exploration, json.dumps(intent)),
                    ).lastrowid
                    db.execute("INSERT INTO traffic_captures VALUES(?,?,?,?,?,?,?,'2026-12-01T10:00:00Z')",
                               (index, task_id, intent_id, f"action-method-{index}", "c" * 64, 200, "d" * 64))
        store = TaskStore(self.h.run_dir / "tasks.sqlite3")
        declared = _declared_actions(store)
        self.assertEqual([row["method"] for row in declared], list(methods))
        events = []
        for index, (method, action) in enumerate(zip(methods, declared, strict=True)):
            event = native_event(index, "/metrics", action_id=action["action_id"], run_id=self.h.run_id)
            event["attributes"]["method"] = method
            event["method"] = method
            event["url"] = "/metrics"
            events.append(event)
        events_file = self.h.root / "events.jsonl"
        events_file.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
        correlation = correlate_gateway_events(declared, enabled=True, events_file=str(events_file)).to_dict()
        self.assertEqual((correlation["status"], correlation["matched_count"], correlation["mismatch_count"]),
                         ("completed", 7, 0))

    def test_legacy_missing_method_defaults_to_get_but_explicit_invalid_method_is_preserved(self):
        self.h.make_run(METRICS)
        from tempera.db.tasks import TaskStore
        store = TaskStore(self.h.run_dir / "tasks.sqlite3")
        with store._connect() as db:
            db.execute("UPDATE nodes SET text=? WHERE kind='intent'",
                       (json.dumps({"kind": "http_get", "url": "http://127.0.0.1:18082/metrics"}),))
        self.assertEqual(_declared_actions(store)[0]["method"], "GET")
        with store._connect() as db:
            db.execute("UPDATE nodes SET text=? WHERE kind='intent'",
                       (json.dumps({"kind": "http_request", "method": "NOT_A_HTTP_METHOD",
                                    "url": "http://127.0.0.1:18082/metrics"}),))
        declared = _declared_actions(store)
        self.assertEqual(declared[0]["method"], "NOT_A_HTTP_METHOD")
        event = native_event(0, "/metrics")
        events_file = self.h.root / "invalid-method-events.jsonl"
        events_file.write_text(json.dumps(event) + "\n", encoding="utf-8")
        correlation = correlate_gateway_events(declared, enabled=True, events_file=str(events_file)).to_dict()
        self.assertEqual(correlation["matches"][0]["match_status"], "method_mismatch")

    def test_query_parameters_are_preserved_in_declared_gateway_actions(self):
        self.h.make_run()
        from tempera.db.tasks import TaskStore
        with TaskStore(self.h.run_dir / "tasks.sqlite3")._connect() as db:
            db.execute("UPDATE nodes SET text=? WHERE kind='intent'", (json.dumps({
                "kind": "http_get", "method": "GET", "url": "http://127.0.0.1:18082/metrics",
                "query": {"BenchmarkTest00656": "canary<b>x</b>", "text": "plain"},
            }),))
        session = self.h.root / "gw" / self.h.run_id
        session.mkdir(parents=True)
        event = native_event(0, "/metrics")
        event["attributes"]["query"] = {"BenchmarkTest00656": "canary<b>x</b>", "text": "plain"}
        (session / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
        (session / "status.json").write_text(json.dumps({"run_id": self.h.run_id, "state": "stopped", "event_count": 1}))
        seal_export(session, self.h.root / "export")
        document = verify_run_with_gateway(self.h.run_dir, self.h.root / "export")
        self.assertEqual(document["correlation"]["matches"][0]["match_status"], "matched")

    def test_a_get_declared_but_head_observed_is_still_a_method_mismatch(self):
        declared = [{"action_id": ACTION, "method": "GET", "url": "http://h/metrics"}]
        event = native_event(0, "/metrics")
        event["attributes"]["method"] = "HEAD"
        path = self.h.root / "events.jsonl"
        path.write_text(json.dumps(event) + "\n")
        result = correlate_gateway_events(declared, enabled=True, events_file=str(path)).to_dict()
        self.assertEqual(result["matches"][0]["match_status"], "method_mismatch")


class UrlComparison(unittest.TestCase):
    def test_the_same_character_written_two_ways_is_the_same_request(self):
        self.assertEqual(_normalize_url_for_comparison("https://a/x/T?T='"), _normalize_url_for_comparison("https://127.0.0.1:8080/x/T?T=%27"))
        self.assertEqual(_normalize_url_for_comparison("http://a/p?q=a b"), _normalize_url_for_comparison("/p?q=a+b"))
        self.assertEqual(_normalize_url_for_comparison("/a%2Fb"), _normalize_url_for_comparison("/a/b"))

    def test_a_different_path_parameter_value_or_order_is_still_a_mismatch(self):
        base = _normalize_url_for_comparison("/x/T?a=1&b=2")
        for other in ("/x/U?a=1&b=2", "/x/T?a=1&b=3", "/x/T?b=2&a=1", "/x/T?a=1", "/x/T"):
            self.assertNotEqual(base, _normalize_url_for_comparison(other), other)

    def test_three_of_the_four_preserved_url_mismatches_were_only_percent_encoding_and_one_is_a_real_difference(self):
        """The 4 `url_mismatch` rows of the 34 stored post-run files. Decoded comparison matches the 3 encoding cases and leaves
        the fourth - the Agent declared a duplicated parameter (Area=1 ... Area=3), the Gateway observed only Area=3 - a mismatch."""
        root = Path(__file__).resolve().parents[1] / "artifacts" / "external-owasp-benchmarkjava-20261203" / "raw"
        rows = [m for f in sorted(root.glob("*/verification-gateway.json"))
                for m in json.loads(f.read_text(encoding="utf-8"))["correlation"]["matches"] if m["match_status"] == "url_mismatch"]
        self.assertEqual(len(rows), 4)
        same = [r for r in rows if _normalize_url_for_comparison(r["declared_url"]) == _normalize_url_for_comparison(r["observed_url"])]
        different = [r for r in rows if r not in same]
        self.assertEqual(len(same), 3)
        self.assertEqual(len(different), 1)
        self.assertIn("Area=1&answer=2&BenchmarkTest01225Area=3", different[0]["declared_url"])
        self.assertNotIn("Area=1", different[0]["observed_url"])

    def test_the_preserved_method_mismatches_are_all_get_declared_for_a_head_observation(self):
        root = Path(__file__).resolve().parents[1] / "artifacts" / "external-owasp-benchmarkjava-20261203" / "raw"
        pairs = {(m["declared_method"], m["observed_method"]) for f in sorted(root.glob("*/verification-gateway.json"))
                 for m in json.loads(f.read_text(encoding="utf-8"))["correlation"]["matches"] if m["match_status"] == "method_mismatch"}
        self.assertEqual(pairs, {("GET", "HEAD")})


from types import SimpleNamespace  # noqa: E402

from tests.verification.test_persisted_verification_and_shadow import Reporter, _Quiet  # noqa: E402


def _reporter_with(**extra):
    """The existing scripted Planner, reporting the same finding with different claim/CWE fields."""
    class Scripted(Reporter):
        def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
            result = super().generate(system_prompt, user_prompt, max_tokens=max_tokens, tools=tools, **kw)
            for call in getattr(result, "tool_calls", ()) or ():
                if call.name == "report_finding":
                    call.arguments.update(extra)
            return result
    return Scripted


class RunnerRecordsWhatPostRunNeeds(_Quiet):
    def run_with(self, **extra):
        cls = _reporter_with(**extra)
        return self.scenario(None, extra={"verification": {"mode": "shadow"}}, model=lambda base: cls(base))

    def test_the_in_run_record_carries_the_cwe_the_agent_reported(self):
        result = self.run_with(cwe_id="CWE-200")
        finding = result["verification_shadow"]["results"][0]["finding"]
        self.assertEqual(finding["cwe_id"], "CWE-200")
        self.assertEqual(finding["claim"]["parameters"], {"status_code": "200"})

    def test_a_claim_the_verifier_cannot_read_is_refused_when_it_is_made(self):
        result = self.run_with(claim_type="http_body_contains", claim_parameters={"value": "metrics"})
        self.assertEqual(result["findings"], [])                     # refused with a field error, not stored as unverifiable

    def test_the_same_finding_with_the_contract_name_is_recorded_with_its_claim(self):
        result = self.run_with(claim_type="http_body_contains", claim_parameters={"marker": "metrics"})
        self.assertEqual([f["status"] for f in result["findings"]], ["confirmed"])
        self.assertEqual(result["verification_shadow"]["results"][0]["finding"]["claim"]["parameters"], {"marker": "metrics"})


if __name__ == "__main__":
    unittest.main()
