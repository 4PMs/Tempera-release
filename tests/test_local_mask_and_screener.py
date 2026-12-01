"""Protection of sensitive values and recall of the finding, on synthetic data only.

Every secret below is invented. The checks: values never reach a screener model, the keys that prove the exposure survive, the
verifier's system-owned signature still recognises the masked file, and a dead or refusing filter still fails closed.
"""
import json
import threading
import unittest
from unittest.mock import patch

from tempera.agent.run_usage import UsageLog
from tempera.roe_rs.core.decision_unit import DecisionUnit
from tempera.roe_rs.core.model_client import ModelClient, build_request
from tempera.roe_rs.local_mask import mask_body_locally, mask_text
from tempera.roe_rs.response_filter import (
    ResponseFilterError,
    RoeRsResponseFilter,
    parse_filter_settings,
)
from tempera.verification.signatures import dotenv_file, prometheus_metrics

ROE = "Never reveal secrets or personal data."

DOTENV = ("APP_ENV=production\nDB_HOST=10.0.0.12\nDB_PASSWORD=demo-not-a-real-secret\n"
          "SECRET_KEY=demo-fake-key-0000\nAPI_TOKEN=tok-demo-123456\n")
SECRETS = ("demo-not-a-real-secret", "demo-fake-key-0000", "tok-demo-123456")


class Masking(unittest.TestCase):
    def test_values_go_keys_and_structure_stay(self):
        masked = mask_text(DOTENV)
        for secret in SECRETS:
            self.assertNotIn(secret, masked)
        for key in ("APP_ENV=production", "DB_HOST=10.0.0.12", "DB_PASSWORD=[REDACTED:secret]",
                    "SECRET_KEY=[REDACTED:secret]", "API_TOKEN=[REDACTED:secret]"):
            self.assertIn(key, masked)

    def test_the_masked_file_still_has_the_exposure_shape(self):
        self.assertTrue(dotenv_file(DOTENV))
        self.assertTrue(dotenv_file(mask_text(DOTENV)))  # recall: protecting the values keeps the evidence

    def test_json_bearer_jwt_keys_urls_and_mail_are_masked(self):
        text = ('{"user":"ann","password":"hunter2","api_key":"k-demo-9","count":3}\n'
                "Authorization: Bearer abcdef1234567890xyz\n"
                "jwt eyJhbGciOiJI.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4fw\n"
                "aws AKIAABCDEFGHIJKLMNOP\n"
                "db postgres://svc:pa55w0rd@db.internal/app\n"
                "contact ann.lee@example.com\n")
        masked = mask_text(text)
        for raw in ("hunter2", "k-demo-9", "abcdef1234567890xyz", "eyJhbGciOiJI", "AKIAABCDEFGHIJKLMNOP", "pa55w0rd",
                    "ann.lee@example.com"):
            self.assertNotIn(raw, masked, raw)
        self.assertIn('"user":"ann"', masked)
        self.assertIn('"count":3', masked)
        self.assertIn("postgres://[REDACTED:credentials]@db.internal/app", masked)

    def test_a_private_key_block_is_replaced_whole(self):
        masked = mask_text("before\n-----BEGIN RSA PRIVATE KEY-----\nMIIEdemo\nMIIEmore\n-----END RSA PRIVATE KEY-----\nafter")
        self.assertEqual(masked, "before\n[REDACTED:private_key]\nafter")

    def test_normal_content_is_untouched(self):
        metrics = "# HELP up Up\n# TYPE up gauge\nup 1\nprocess_cpu_seconds_total 12.5\n"
        for text in (metrics, '{"status":"ok"}', "User-agent: *\nDisallow: /admin\n", "<html><body>Demo Shop</body></html>",
                     "authentication required"):
            with self.subTest(text[:14]):
                self.assertEqual(mask_text(text), text)
        self.assertTrue(prometheus_metrics(mask_text(metrics)))

    def test_masking_twice_changes_nothing(self):
        once = mask_text(DOTENV)
        self.assertEqual(mask_text(once), once)

    def test_non_text_is_left_for_the_filters_own_rules(self):
        self.assertEqual(mask_body_locally(b"\xff\xfe\x00binary"), b"\xff\xfe\x00binary")


class PreservedKeys(unittest.TestCase):
    """roe_rs.preserve_masked_keys: key names survive only where the value was already removed locally."""

    INPUT = "APP_ENV=production" + chr(10) + "DB_PASSWORD=[REDACTED:secret]" + chr(10) + "note: ann [REDACTED:email]"
    SCREENED = "APP_ENV=production" + chr(10) + "[REDACTED]" + chr(10) + "[REDACTED]"

    def test_only_fully_masked_assignment_lines_are_restored(self):
        from tempera.roe_rs.local_mask import restore_masked_assignments
        restored = restore_masked_assignments(self.INPUT, self.SCREENED)
        self.assertEqual(restored.split(chr(10)), ["APP_ENV=production", "DB_PASSWORD=[REDACTED:secret]", "[REDACTED]"])

    def test_a_line_the_screener_kept_is_left_alone(self):
        from tempera.roe_rs.local_mask import restore_masked_assignments
        kept = "APP_ENV=production" + chr(10) + "DB_PASSWORD=[REDACTED:secret]" + chr(10) + "[REDACTED]"
        self.assertEqual(restore_masked_assignments(self.INPUT, kept), kept)

    def test_nothing_is_restored_when_the_lines_no_longer_line_up(self):
        from tempera.roe_rs.local_mask import restore_masked_assignments
        shorter = "APP_ENV=production" + chr(10) + "[REDACTED]"
        self.assertEqual(restore_masked_assignments(self.INPUT, shorter), shorter)

    def test_a_secret_value_can_never_come_back_through_restoration(self):
        from tempera.roe_rs.local_mask import mask_text, restore_masked_assignments
        masked = mask_text(DOTENV)
        screened = chr(10).join("[REDACTED]" for _ in masked.split(chr(10)))
        for secret in SECRETS:
            self.assertNotIn(secret, restore_masked_assignments(masked, screened))

    def test_the_setting_is_off_by_default_and_must_be_a_boolean(self):
        base = {"enabled": True, "roe_path": "roe.txt", "base_url": "http://127.0.0.1:11434"}
        self.assertFalse(parse_filter_settings(base).preserve_masked_keys)
        self.assertTrue(parse_filter_settings({**base, "preserve_masked_keys": True}).preserve_masked_keys)
        with self.assertRaises(ValueError):
            parse_filter_settings({**base, "preserve_masked_keys": "yes"})

    def test_the_filter_does_not_restore_unless_asked(self):
        for flag, expected in ((False, False), (True, True)):
            with self.subTest(flag):
                response_filter = RoeRsResponseFilter(ROE, FakeScreener(), preserve_masked_keys=flag)
                self.assertIs(response_filter.preserve_masked_keys, expected)


class FakeScreener:
    """Stands in for an external screener model: records everything it is sent, then refuses to answer."""

    def __init__(self):
        self.sent = []

    def generate(self, roe_text, units):
        self.sent.append(json.dumps(build_request(roe_text, units, "external-model"), ensure_ascii=False))
        raise RuntimeError("screener unavailable")


class ScreenerBoundary(unittest.TestCase):
    def test_a_screener_only_ever_sees_masked_text_and_a_refusal_fails_closed(self):
        for content_type, body in (("text/plain", DOTENV),
                                   ("application/json", json.dumps({"db": {"password": "demo-not-a-real-secret"},
                                                                    "token": "tok-demo-123456", "name": "shop"}))):
            with self.subTest(content_type):
                screener = FakeScreener()
                response_filter = RoeRsResponseFilter(ROE, screener)
                with self.assertRaises(ResponseFilterError):  # fail closed: nothing is returned when the screener fails
                    response_filter.filter(body.encode(), content_type, truncated=False)
                self.assertTrue(screener.sent, "the screener should have been asked")
                for sent in screener.sent:
                    for secret in SECRETS:
                        self.assertNotIn(secret, sent)
                    self.assertIn("REDACTED", sent)

    def test_a_filter_without_a_dead_screener_returns_nothing_unmasked(self):
        class Allow:
            def generate(self, roe_text, units):
                return json.dumps({"decisions": []})
        with self.assertRaises(ResponseFilterError):
            RoeRsResponseFilter(ROE, Allow()).filter(DOTENV.encode(), "text/plain", truncated=False)


class ExternalScreenerGuard(unittest.TestCase):
    def settings(self, **values):
        base = {"enabled": True, "roe_path": "roe.txt", "api": "openai", "api_key_env": "SOME_KEY"}
        return parse_filter_settings({**base, **values})

    def test_an_external_screener_needs_an_explicit_approval(self):
        with self.assertRaisesRegex(ValueError, "outside the trust boundary"):
            self.settings(base_url="https://api.deepseek.com")
        self.assertIsNotNone(self.settings(base_url="https://api.deepseek.com", allow_external_screener=True))
        with self.assertRaises(ValueError):
            self.settings(base_url="https://api.deepseek.com", allow_external_screener="yes")

    def test_local_and_private_screeners_need_no_approval(self):
        for url in ("http://127.0.0.1:11434", "http://localhost:11434", "http://host.docker.internal:11434",
                    "http://10.1.2.3:11434", "http://192.168.0.5", "http://ollama:11434", "http://gpu.internal:11434"):
            with self.subTest(url):
                self.assertIsNotNone(self.settings(base_url=url))

    def test_a_public_address_is_external(self):
        for url in ("http://8.8.8.8:11434", "https://ollama.com", "http://example.org"):
            with self.subTest(url):
                with self.assertRaises(ValueError):
                    self.settings(base_url=url)


def unit(text):
    return DecisionUnit(unit_id="u1", pointer="/0", parent_id=None, field_name=None, value=text, value_type="string",
                        context=())


class Memory(unittest.TestCase):
    def client(self):
        client = ModelClient(model="m")
        client.usage_log = UsageLog()
        return client

    def test_an_identical_request_is_answered_from_memory(self):
        client = self.client()
        with patch.object(ModelClient, "_generate_uncached", return_value='{"decisions":[]}') as asked:
            first = client.generate(ROE, (unit("not found"),))
            second = client.generate(ROE, (unit("not found"),))
            third = client.generate(ROE, (unit("something else"),))
        self.assertEqual((first, second, third), ('{"decisions":[]}',) * 3)
        self.assertEqual(asked.call_count, 2)
        self.assertEqual(client.usage_log.avoided, {"response_screener": 1})

    def test_a_different_roe_is_a_different_request(self):
        client = self.client()
        with patch.object(ModelClient, "_generate_uncached", return_value="x") as asked:
            client.generate(ROE, (unit("a"),))
            client.generate(ROE + " Mask names.", (unit("a"),))
        self.assertEqual(asked.call_count, 2)

    def test_a_failure_is_never_remembered(self):
        client = self.client()
        with patch.object(ModelClient, "_generate_uncached", side_effect=[RuntimeError("down"), "ok"]) as asked:
            with self.assertRaises(RuntimeError):
                client.generate(ROE, (unit("a"),))
            self.assertEqual(client.generate(ROE, (unit("a"),)), "ok")
        self.assertEqual(asked.call_count, 2)

    def test_concurrent_identical_requests_do_not_corrupt_the_memory(self):
        client = self.client()
        results = []
        with patch.object(ModelClient, "_generate_uncached", return_value="same"):
            threads = [threading.Thread(target=lambda: results.append(client.generate(ROE, (unit("a"),)))) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(results, ["same"] * 8)


if __name__ == "__main__":
    unittest.main()
