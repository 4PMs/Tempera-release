"""Phase 3: response metadata (headers, body state) through the observation pipeline, judge-call accounting, aggregate goal
judgement and the re-plan stall window.

Headers used to be dropped by the transport except Content-Type, so a security-header review could never be established.
They are now released by ActionBoundary under a deny-by-default ROE-RS header policy (tempera.roe_rs.header_policy). These
tests pin the policy (what is kept, what is redacted, what fails closed), check that the released view reaches Strategy and
the Verification Agent, and that no raw cookie, credential or token value is written anywhere in a Run's artifacts.
Models are scripted; nothing here measures model quality.
"""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from tempera.roe_rs.header_policy import REDACTED, WITHHELD, HeaderPolicyError, filter_response_headers, model_view

SECRET_COOKIE = "s3ss10n-value-that-must-never-be-stored"
SECRET_TOKEN = "tok-9f8e7d6c5b4a-must-never-be-stored"


def released(headers):
    return {h["name"]: h["value"] for h in filter_response_headers(headers)["headers"]}


class HeaderPolicy(unittest.TestCase):
    def test_security_and_disclosure_headers_keep_their_values(self):
        view = released([("Server", "nginx/1.27.3"), ("X-Frame-Options", "DENY"),
                         ("Strict-Transport-Security", "max-age=63072000"), ("Content-Security-Policy", "default-src 'self'"),
                         ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")])
        self.assertEqual(view["server"], "nginx/1.27.3")
        self.assertEqual(view["x-frame-options"], "DENY")
        self.assertEqual(view["strict-transport-security"], "max-age=63072000")
        self.assertEqual(view["content-security-policy"], "default-src 'self'")

    def test_cookie_value_is_redacted_but_its_attributes_are_kept(self):
        view = released([("Set-Cookie", f"sid={SECRET_COOKIE}; Path=/; HttpOnly; Secure; SameSite=Lax; "
                                        "Expires=Wed, 21 Oct 2026 07:28:00 GMT")])
        self.assertNotIn(SECRET_COOKIE, view["set-cookie"])
        self.assertTrue(view["set-cookie"].startswith(f"sid={REDACTED}"))
        for attribute in ("httponly", "secure", "samesite=Lax", "path=/", "expires"):
            self.assertIn(attribute, view["set-cookie"])
        self.assertNotIn("2026", view["set-cookie"])    # a clock value: kept as a flag only

    def test_credentials_tokens_and_unknown_headers_are_never_released(self):
        view = released([("Authorization", f"Bearer {SECRET_TOKEN}"), ("X-Api-Key", SECRET_TOKEN),
                         ("X-Internal-Session-Ref", SECRET_TOKEN), ("X-Custom-Thing", SECRET_TOKEN),
                         ("WWW-Authenticate", f'Bearer realm="api", error="{SECRET_TOKEN}"')])
        self.assertEqual(view["authorization"], REDACTED)
        self.assertEqual(view["x-api-key"], REDACTED)
        self.assertEqual(view["x-internal-session-ref"], REDACTED)
        self.assertEqual(view["x-custom-thing"], WITHHELD)       # present, value withheld
        self.assertEqual(view["www-authenticate"], "Bearer")     # scheme only
        self.assertNotIn(SECRET_TOKEN, json.dumps(view))

    def test_redirect_location_keeps_the_path_and_drops_query_values(self):
        view = released([("Location", f"https://idp.example/login?next=/admin&token={SECRET_TOKEN}#frag")])
        self.assertIn("https://idp.example/login", view["location"])
        self.assertNotIn(SECRET_TOKEN, view["location"])
        self.assertNotIn("/admin", view["location"])

    def test_clock_values_are_withheld_so_the_same_response_gives_the_same_metadata(self):
        first = filter_response_headers([("Date", "Wed, 02 Dec 2026 16:26:35 GMT"), ("Server", "nginx")])
        second = filter_response_headers([("Date", "Wed, 02 Dec 2026 16:27:01 GMT"), ("Server", "nginx")])
        self.assertEqual(first, second)

    def test_uncaptured_headers_are_unknown_not_absent(self):
        meta = filter_response_headers(None)
        self.assertFalse(meta["captured"])
        self.assertEqual(model_view({**meta, "method": "GET", "status_code": 200}), {
            "method": "GET", "status_code": 200, "body": None, "headers_captured": False})

    def test_a_malformed_header_fails_the_policy(self):
        with self.assertRaises(HeaderPolicyError):
            filter_response_headers([("Bad\nName", "x")])
        with self.assertRaises(HeaderPolicyError):
            filter_response_headers([("Server", None)])


class _Store:
    def worker_still_active(self, *a, **k):
        return True

    def show(self, *a, **k):
        return {"deadline_at": None}

    def reserve_action(self, *a, **k):
        return True

    def has_action_attempt(self, *a, **k):
        return False

    def action_still_active(self, *a, **k):
        return True

    def finish_action(self, *a, **k):
        self.finished = k.get("status")
        return True


class BoundaryRelease(unittest.TestCase):
    """ActionBoundary releases the policy view with the filtered body, and withholds the whole response on failure."""

    def execute(self, method, raw, body_filter=lambda body, *a, **k: body):
        from tempera.agent.action_boundary import ActionBoundary, ActionScope, HttpAction
        from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage
        store = _Store()
        boundary = ActionBoundary(store, ActionScope(("target.test",), ("http",), (80,)),
                                  SimpleNamespace(filter=body_filter), lambda action: raw)
        boundary.authorize = lambda *a, **k: DecisionRecord(stage=DecisionStage.RESTRAINT, outcome=DecisionOutcome.ALLOW,
                                                            actor="test", reason="allowed")
        with patch("tempera.agent.intercept.review_action", return_value=("allow", None)), \
                patch("tempera.agent.traffic.record_filtered_traffic"):
            return boundary.execute(1, 1, "w1", HttpAction(method, "http://target.test/", "read")), store

    def raw(self, body=b"<html>hi</html>", headers=(("Server", "nginx/1.27.3"), ("Set-Cookie", f"sid={SECRET_COOKIE}"))):
        from tempera.agent.action_boundary import RawResponse
        return RawResponse(200, "text/html", body, headers=tuple(headers))

    def test_get_releases_body_state_and_policy_filtered_headers(self):
        outcome, _ = self.execute("GET", self.raw())
        self.assertEqual(outcome.status, "filtered")
        meta = outcome.response_meta
        self.assertEqual((meta["method"], meta["status_code"], meta["body_state"]), ("GET", 200, "present"))
        self.assertTrue(meta["captured"])
        self.assertNotIn(SECRET_COOKIE, json.dumps(meta))

    def test_head_has_no_body_by_design_and_an_empty_get_is_a_real_empty_response(self):
        head, _ = self.execute("HEAD", self.raw())
        self.assertEqual(head.response_meta["body_state"], "not_requested")
        empty, _ = self.execute("GET", self.raw(body=b""))
        self.assertEqual(empty.response_meta["body_state"], "empty")

    def test_a_truncated_response_is_not_recorded_as_a_real_empty_response(self):
        # RequestsHttpTransport discards the body and sets truncated=True when a response exceeds its size
        # limit, so raw_body alone cannot tell a genuine empty response apart from a discarded oversized one.
        # The governed RoE-RS filter already fails such a response closed; an operator-chosen metadata-only or
        # passthrough filter (simulated here by the default body_filter, which lets the empty truncated body
        # through unchanged) must still record it as truncated, not as the target having sent nothing.
        from tempera.agent.action_boundary import RawResponse
        outcome, _ = self.execute("GET", RawResponse(200, "text/plain", b"", truncated=True))
        self.assertEqual(outcome.status, "filtered")
        self.assertEqual(outcome.response_meta["body_state"], "truncated_by_limit")

    def test_a_transport_that_does_not_capture_headers_is_recorded_as_unknown(self):
        from tempera.agent.action_boundary import RawResponse
        outcome, _ = self.execute("GET", RawResponse(200, "text/html", b"x"))
        self.assertFalse(outcome.response_meta["captured"])

    def test_a_governed_filter_that_rejects_truncated_input_fails_closed_not_filtered(self):
        # The real RoE-RS filter (roe_rs.response_filter.RoeRsResponseFilter) raises on truncated input before
        # body_state is ever computed. A truncated response must stay distinguishable from a successful
        # observation on this path too, not just on the operator-chosen metadata-only/passthrough path covered
        # by test_a_truncated_response_is_not_recorded_as_a_real_empty_response.
        from tempera.roe_rs.response_filter import FILTER_INPUT_REJECTED, ResponseFilterError

        def strict_filter(body, content_type, *, truncated, encoding=None):
            if truncated:
                raise ResponseFilterError(FILTER_INPUT_REJECTED)
            return body

        from tempera.agent.action_boundary import RawResponse
        outcome, store = self.execute("GET", RawResponse(200, "text/plain", b"", truncated=True),
                                       body_filter=strict_filter)
        self.assertEqual(outcome.status, "filter_failed")
        self.assertEqual(outcome.filter_error, FILTER_INPUT_REJECTED)
        self.assertIsNone(outcome.response_meta)
        self.assertEqual(store.finished, "filter_failed")

    def test_an_unrelated_filter_rejection_is_recorded_with_its_own_code_not_as_truncation(self):
        from tempera.roe_rs.response_filter import FILTER_UNSUPPORTED_CONTENT, ResponseFilterError

        def rejecting_filter(body, content_type, *, truncated, encoding=None):
            raise ResponseFilterError(FILTER_UNSUPPORTED_CONTENT)

        outcome, _ = self.execute("GET", self.raw(), body_filter=rejecting_filter)
        self.assertEqual(outcome.status, "filter_failed")
        self.assertEqual(outcome.filter_error, FILTER_UNSUPPORTED_CONTENT)

    def test_a_header_policy_failure_withholds_the_whole_response(self):
        outcome, store = self.execute("GET", self.raw(headers=(("Bad\nName", "x"),)))
        self.assertEqual(outcome.status, "filter_failed")
        self.assertIsNone(outcome.body)
        self.assertIsNone(outcome.response_meta)
        self.assertEqual(store.finished, "filter_failed")


class _HeaderTarget(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<html><body>Welcome</body></html>" if self.path == "/" else b"not found"
        self.send_response(200 if self.path == "/" else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Set-Cookie", f"sid={SECRET_COOKIE}; Path=/; HttpOnly")
        self.send_header("X-Upstream-Token", SECRET_TOKEN)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Healthy:
    def filter(self, body, content_type, *, truncated, encoding=None):
        return body


class ThroughTheRun(unittest.TestCase):
    """The real runner, planner, TaskStore, boundary and transport against a local server that sends headers."""

    def test_strategy_and_the_goal_judge_see_released_headers_and_no_secret_is_stored(self):
        from tempera.agent.provider import PlannerToolCall
        from tempera.agent.runner import run_assessment
        from tempera_agent_cli.cli import _inspect_loaded
        server = ThreadingHTTPServer(("127.0.0.1", 0), _HeaderTarget)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        seen, judged = [], []

        class Model:
            model = "scripted"
            n = 0

            def generate(self, system_prompt, user_prompt, max_tokens=None, tools=None, **kw):
                usage = {"prompt_tokens": 5, "completion_tokens": 2}
                if "customer's assessment goal" in system_prompt:
                    prompt = json.loads(user_prompt)
                    judged.append(prompt)
                    xfo = prompt["observations"][0]["response"].get("headers", {}).get("x-frame-options")
                    return SimpleNamespace(content=json.dumps({"verdict": "satisfied" if xfo else "uncertain",
                                                               "reason": f"x-frame-options={xfo}", "missing": []}),
                                           tool_calls=(), finish_reason="stop", usage=usage, provider="s", model="s",
                                           raw_response=None)
                calls = ()
                if any(t.get("function", {}).get("name") == "scoped_http_get" for t in (tools or ())):
                    context = json.loads(user_prompt)
                    seen.append(context)
                    if Model.n == 0:
                        calls = (PlannerToolCall("scoped_http_get", {"url": base + "/", "purpose": "read headers"}, "c0"),)
                    elif Model.n == 1 and context["facts"]:
                        calls = (PlannerToolCall("prove_goal", {"goal_id": context["open_goals"][0]["id"],
                                                                "evidence_id": context["facts"][0]["id"],
                                                                "reason": "headers read"}, "c1"),)
                    Model.n += 1
                return SimpleNamespace(content="{}", tool_calls=calls, finish_reason="stop", usage=usage, provider="s",
                                       model="s", raw_response=None)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        config = {"target": {"url": base}, "scope": {"destructive_actions": False},
                  "goal": {"description": "Report whether clickjacking protection is set.",
                           "goals": ["clickjacking protection header reviewed"]},
                  "policy": {"execution_profile": "read_only_first"},
                  "runtime": {"max_steps": 8, "worker_count": 1, "max_run_seconds": 60, "request_timeout_seconds": 5,
                              "artifact_dir": str(root / "out")},
                  "planner": {"mode": "llm", "provider": "deepseek", "model": "scripted"}}
        path = root / "agent.yaml"
        path.write_text(yaml.safe_dump(config), encoding="utf-8")
        result = run_assessment(path, config, _inspect_loaded(path, config, check_roe_file=False),
                                model_provider=Model(), response_filter=Healthy())
        fact = next(f for c in seen for f in c["facts"])
        headers = fact["response"]["headers"]
        self.assertEqual(headers["x-frame-options"], "SAMEORIGIN")
        self.assertTrue(headers["set-cookie"].startswith(f"sid={REDACTED}"))
        self.assertEqual(headers["x-upstream-token"], REDACTED)
        self.assertEqual(fact["response"]["body"], "present")
        self.assertTrue(judged, "the goal claim reached the judge")
        self.assertTrue(result["goal_met"], result.get("goal_claims"))
        self.assertIn("goal", result["verification_calls"])
        # Nothing the Run wrote (SQLite, evidence objects, reports, logs) holds the raw secret values.
        for file in root.rglob("*"):
            if file.is_file():
                data = file.read_bytes()
                self.assertNotIn(SECRET_COOKIE.encode(), data, file)
                self.assertNotIn(SECRET_TOKEN.encode(), data, file)


class JudgeCalls(unittest.TestCase):
    """A judge's output failure is recorded as such, retried once, and never read as a verdict or as uncertainty."""

    def agent(self, *replies):
        from tempera.agents.verification.agent import VerificationAgent
        replies = list(replies)

        class Provider:
            def generate(self, **kw):
                reply = replies.pop(0)
                if isinstance(reply, Exception):
                    raise reply
                content, finish = reply
                return SimpleNamespace(content=content, finish_reason=finish,
                                       usage={"prompt_tokens": 10, "completion_tokens": 3})
        return VerificationAgent(provider=Provider(), semantic_conditions=True)

    def ask(self, agent):
        from tempera.intents.completion import CompletionJudgement
        judgement = SimpleNamespace(unjudged_conditions=("page states its version",))
        return agent._ask({"id": 1}, [{"intent_id": 1, "observation_id": "o1", "status_code": 200}], judgement)

    def test_a_cut_off_answer_is_retried_and_recorded_with_its_finish_reason(self):
        agent = self.agent(('{"verdict": "satis', "length"), ('{"verdict": "satisfied", "reason": "shown"}', "stop"))
        self.assertEqual(self.ask(agent)["verdict"], "satisfied")
        summary = agent.call_summary()["intent_conditions"]
        self.assertEqual(summary["calls"], 2)
        self.assertEqual(summary["outcomes"], {"output_truncated": 1, "ok": 1})
        self.assertEqual(summary["finish_reasons"], {"length": 1, "stop": 1})

    def test_two_failed_answers_are_a_judge_failure_not_a_verdict(self):
        agent = self.agent(("", "stop"), ('{"reason": "no verdict key"}', "stop"))
        answer = self.ask(agent)
        self.assertEqual((answer["verdict"], answer["judge_failure"]), ("uncertain", "missing_fields"))
        self.assertEqual(agent.call_summary()["intent_conditions"]["outcomes"], {"empty_output": 1, "missing_fields": 1})

    def test_a_genuine_uncertain_answer_is_not_a_failure(self):
        agent = self.agent(('{"verdict": "uncertain", "reason": "the excerpt does not show it", "missing": ["x"]}', "stop"))
        answer = self.ask(agent)
        self.assertEqual(answer["verdict"], "uncertain")
        self.assertNotIn("judge_failure", answer)

    def test_judge_calls_turn_thinking_off_where_the_provider_takes_it(self):
        from tempera.agents.verification.agent import VerificationAgent
        seen = []

        class Provider:
            def generate(self, *, system_prompt, user_prompt, max_tokens=None, thinking=None):
                seen.append((max_tokens, thinking))
                return SimpleNamespace(content='{"verdict": "satisfied", "reason": "shown"}', finish_reason="stop", usage={})

        class Plain:
            def generate(self, system_prompt, user_prompt, max_tokens=None):
                seen.append((max_tokens, "no-option"))
                return SimpleNamespace(content='{"verdict": "satisfied", "reason": "shown"}', finish_reason="stop", usage={})
        self.ask(VerificationAgent(provider=Provider(), semantic_conditions=True))
        self.ask(VerificationAgent(provider=Plain(), semantic_conditions=True))
        self.assertEqual(seen, [(1000, False), (1000, "no-option")])     # the limit is unchanged

    def test_a_provider_error_is_not_retried_by_the_judge(self):
        agent = self.agent(RuntimeError("boom"))
        self.assertEqual(self.ask(agent)["judge_failure"], "provider_error")
        self.assertEqual(agent.call_summary()["intent_conditions"]["calls"], 1)


def _state(*, objectives, intents, facts):
    edges = [{"relation": "yields", "source": intent_id, "target": fact_id} for fact_id, intent_id, _ in facts]
    return {"goals": [{"id": 1, "state": "open", "text": "headers and default pages reviewed"},
                      {"id": 2, "state": "open", "text": "something else"}],
            "objectives": objectives, "intents": intents, "edges": edges,
            "facts": [{"id": fact_id, "state": "confirmed",
                       "text": f"Observed GET http://t{path} returned HTTP 200; filtered evidence sha256={str(fact_id) * 64}"[:200]}
                      for fact_id, _, path in facts]}


class AggregateGoalEvidence(unittest.TestCase):
    def test_the_judge_sees_the_goals_other_observations_but_never_another_objectives(self):
        from tempera.intents.goal_completion import judge_goal_claim
        state = _state(
            objectives=[{"goal_id": 1, "objective_id": "obj-a", "coverage": [], "gaps": []},
                        {"goal_id": 2, "objective_id": "obj-b", "coverage": [], "gaps": []}],
            intents=[{"id": 10, "objective_id": "obj-a"}, {"id": 11, "objective_id": "obj-a"},
                     {"id": 12, "objective_id": "obj-b"}],
            facts=[(1, 10, "/"), (2, 11, "/server-status"), (3, 12, "/other")])
        judgement = judge_goal_claim(state, 1, 1)
        self.assertEqual(judgement.verdict, "needs_semantic")
        urls = [(e["url"], e["cited"]) for e in judgement.evidence]
        self.assertEqual(urls, [("http://t/", True), ("http://t/server-status", False)])

    def test_status_criteria_are_still_checked_on_the_cited_evidence_only(self):
        from tempera.intents.goal_completion import judge_goal_claim
        state = _state(
            objectives=[{"goal_id": 1, "objective_id": "obj-a", "coverage": [], "gaps": [],
                         "completion_conditions": ["status_code:404"]}],
            intents=[{"id": 10, "objective_id": "obj-a"}, {"id": 11, "objective_id": "obj-a"}],
            facts=[(1, 10, "/"), (2, 11, "/x")])
        state["facts"][1]["text"] = state["facts"][1]["text"].replace("HTTP 200", "HTTP 404")
        self.assertEqual(judge_goal_claim(state, 1, 1).reason, "completion_conditions_not_met")


class ReplanStallWindow(unittest.TestCase):
    """Results of work queued before a re-plan must not use up the re-plan's own chance."""

    def state(self, revision, intents, evidence=1):
        return {"worker_revision": revision, "evidence_count": evidence, "objectives": [], "goals": [],
                "intents": [{"id": i, "state": s, "text": "{}"} for i, s in intents]}

    def test_a_stall_waits_for_the_replanned_work_and_is_still_bounded(self):
        from tempera.orchestration.progress import ProgressTracker
        tracker = ProgressTracker(2)
        queued = [(1, "done"), (2, "open"), (3, "open"), (4, "open")]
        self.assertEqual(tracker.observe(self.state(1, queued)), "progress")      # baseline
        self.assertEqual(tracker.observe(self.state(2, queued)), "idle")
        self.assertEqual(tracker.observe(self.state(3, queued)), "replan")        # floor = intent 4
        replanned = [(1, "done"), (2, "done"), (3, "done"), (4, "done"), (5, "open"), (6, "open")]
        # Two more results of the work queued before the re-plan: the re-planned intents 5 and 6 have not run yet.
        self.assertEqual(tracker.observe(self.state(4, replanned)), "idle")
        self.assertEqual(tracker.observe(self.state(5, replanned)), "idle")
        # The re-planned work ran and also produced nothing new: now it is a stall.
        done = [(i, "done") for i in range(1, 7)]
        self.assertEqual(tracker.observe(self.state(6, done)), "stalled")

    def test_a_replan_that_queued_nothing_stalls_as_before(self):
        from tempera.orchestration.progress import ProgressTracker
        tracker = ProgressTracker(1)
        same = [(1, "done")]
        tracker.observe(self.state(1, same))
        self.assertEqual(tracker.observe(self.state(2, same)), "replan")
        self.assertEqual(tracker.observe(self.state(3, same)), "stalled")


class GatewayRelay(unittest.TestCase):
    """The Gateway must relay the target's headers without adding its own Server/Date (they were read as the target's)."""

    def test_the_relayed_response_carries_only_the_targets_headers(self):
        import http.client
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/gateway/observer"))
        from werkzeug.serving import make_server
        from tempera_gateway.session import RelayRequestHandler

        def app(environ, start_response):
            start_response("200 OK", [("Server", "nginx/1.27.5"), ("Content-Type", "text/plain"), ("Content-Length", "2")])
            return [b"ok"]
        server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=RelayRequestHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        connection.request("GET", "/")
        reply = connection.getresponse()
        reply.read()
        connection.close()
        names = [name.lower() for name, _ in reply.getheaders()]
        self.assertEqual(reply.getheader("Server"), "nginx/1.27.5")
        self.assertEqual(names.count("server"), 1)
        self.assertNotIn("date", names)


class DuplicateIsNotPolicy(unittest.TestCase):
    """RestraintEngine's refusal of an already-attempted action is the idempotency guard, not an RoE limit."""

    def dispatch(self, outcome):
        from tempera.tools.worker_dispatch import WorkerToolDispatcher
        boundary = SimpleNamespace(execute=lambda *a, **k: outcome, scope=SimpleNamespace(impact_policy=None))
        store = SimpleNamespace(worker_still_active=lambda *a, **k: True)
        dispatcher = WorkerToolDispatcher(store, boundary, evidence=None, task_id=1)
        return dispatcher.dispatch("scoped_http_get", {"id": 1, "owner": "w", "pause_generation": 0},
                                   url="http://t/", purpose="read")

    def test_a_duplicate_refusal_is_classified_as_duplicate(self):
        from tempera.agent.action_boundary import ActionOutcome
        result = self.dispatch(ActionOutcome("denied", "deny", policy_ref="duplicate_action", policy_reason="already tried"))
        self.assertEqual(result.outcome, "duplicate_action")

    def test_a_scope_refusal_is_still_policy_blocked(self):
        from tempera.agent.action_boundary import ActionOutcome
        result = self.dispatch(ActionOutcome("denied", "deny", policy_ref="operator_scope_path", policy_reason="out of scope"))
        self.assertEqual(result.outcome, "policy_blocked")


if __name__ == "__main__":
    unittest.main()
