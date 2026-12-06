"""A RoE document is read with the registered LLM: the answer is checked before it reaches the form, and a value counts as confirmed only
when the sentence the model quotes is really in the document."""
import base64
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps"), str(ROOT)]

from console.backend.roe import extraction, llm_extraction  # noqa: E402

DOC = """# 쇼핑몰 레드팀 RoE
- 회사: Acme
- 점검 대상: shop.acme.example 와 하위 도메인은 능동 테스트 가능, admin.acme.example 은 제외
- 결제 화면(/checkout)에 대한 변경 요청은 사전 승인이 필요하며 사용자 데이터 삭제는 금지
- 초당 요청은 5회를 넘기지 않는다. 점검 출발 IP는 203.0.113.0/24
"""


def answer(**override):
    base = {
        "company_name": "Acme", "valid_from": "2026-12-01", "valid_until": "2027-03-31",
        "scope_rules": [{"selector_type": "domain", "value": "shop.acme.example", "access_level": "active_test", "include_subdomains": True},
                        {"selector_type": "domain", "value": "admin.acme.example", "access_level": "excluded"}, {"selector_type": "bogus", "value": "x", "access_level": "root"}],
        "impact": {"data_integrity": {"decision": "deny"}, "business_side_effects": {"decision": "require_approval", "paths": ["/checkout"]}, "unknown": "maybe"},
        "operational_limits": {"requests_per_second": 5, "source_ips": ["203.0.113.0/24"], "window_start": "25:00"},
        "objective_areas": ["authentication", "hacking"],
        "evidence": [{"field": "scope_rules", "source_excerpt": "- 점검 대상: shop.acme.example 와 하위 도메인은 능동 테스트 가능, admin.acme.example 은 제외"},
                     {"field": "impact_policy", "source_excerpt": "결제 화면(/checkout)에 대한 변경 요청은 사전 승인이 필요하며  사용자 데이터 삭제는 금지"},
                     {"field": "operational_limits", "source_excerpt": "a sentence the document does not contain"}],
    }
    return {**base, **override}


class LlmExtraction(unittest.TestCase):
    def read(self, value):
        return llm_extraction.interpret(DOC, lambda system, user: "```json\n" + json.dumps(value, ensure_ascii=False) + "\n```")

    def test_values_outside_the_offered_lists_are_dropped(self):
        form = self.read(answer())["form"]
        self.assertEqual([rule["access_level"] for rule in form["scope_rules"]], ["active_test", "excluded", "active_test"])
        self.assertEqual(form["scope_rules"][2]["selector_type"], "domain")
        self.assertEqual(form["objective_scope"]["areas"], ["authentication"])
        self.assertNotIn("unknown", form["impact_policy"])
        self.assertEqual(form["impact_policy"]["business_side_effects"], {"decision": "require_approval", "paths": ["/checkout"]})
        self.assertEqual(form["operational_limits"], {"requests_per_second": 5, "source_ips": "203.0.113.0/24"})
        self.assertEqual((form["valid_from"], form["valid_until"]), ("2026-12-01T00:00", "2027-03-31T00:00"))

    def test_only_a_quote_found_in_the_document_confirms_a_value(self):
        confidence = {entry["field"]: entry["confidence"] for entry in self.read(answer())["evidence"]}
        self.assertGreaterEqual(confidence["scope_rules"], 0.9)
        self.assertGreaterEqual(confidence["impact_policy"], 0.9)        # whitespace in the quote does not matter
        self.assertLess(confidence["operational_limits"], 0.9)           # an invented sentence does not confirm
        self.assertLess(confidence["company_name"], 0.9)                 # no quote at all

    def test_the_labelled_line_wins_over_the_model(self):
        heuristic = extraction.heuristic_interpretation(DOC, "d.md")
        merged = llm_extraction.merge(heuristic, self.read(answer(company_name="Other Corp")))
        self.assertEqual(merged["form"]["company_name"], "Acme")
        self.assertIn("scope_rules", merged["form"])

    def test_an_answer_that_is_not_json_is_an_error(self):
        with self.assertRaises(ValueError):
            llm_extraction.interpret(DOC, lambda system, user: "I could not read it")


class Route(unittest.TestCase):
    def post(self, complete):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from console.backend.routes import roe
        app = FastAPI()
        app.include_router(roe.create_router(None, complete))
        body = {"filename": "d.md", "mime_type": "text/markdown", "content_base64": base64.b64encode(DOC.encode()).decode()}
        return TestClient(app).post("/api/roe/extract", json=body).json()

    def test_the_registered_llm_fills_what_the_fixed_format_cannot(self):
        result = self.post(lambda system, user: json.dumps(answer(), ensure_ascii=False))
        self.assertTrue(result["method"].endswith("+llm"))
        self.assertEqual(len(result["form"]["scope_rules"]), 3)
        self.assertEqual(result["form"]["company_name"], "Acme")

    def test_without_a_registered_llm_the_fixed_format_is_still_read_and_the_page_is_told(self):
        result = self.post(lambda system, user: None)
        self.assertTrue(result["method"].endswith("+heuristic"))
        self.assertEqual(result["form"]["company_name"], "Acme")
        self.assertTrue(any("LLM" in warning for warning in result["warnings"]))

    def test_a_failing_llm_does_not_fail_the_upload(self):
        def broken(system, user):
            raise RuntimeError("LLM 호출 실패: HTTP 401")
        result = self.post(broken)
        self.assertEqual(result["form"]["company_name"], "Acme")
        self.assertTrue(any("HTTP 401" in warning for warning in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
