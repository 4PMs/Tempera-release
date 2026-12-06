"""The screener's decision memory and preserve_masked_keys, checked end to end through the real filter on synthetic data.

Two questions: can the memory carry anything between customers, Runs or policies, or keep a raw secret? And can preserve_masked_keys
ever let a secret value out, whatever the screener says? Everything below is invented.
"""
import json
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tempera.roe_rs.core.model_client import ModelClient, build_request
from tempera.roe_rs.local_mask import mask_text
from tempera.roe_rs.response_filter import ResponseFilterError, RoeRsResponseFilter

ROE = "- Never reveal secret values or personal data." + chr(10) + "- Key names and metric names may be kept."
ROE_QUOTE = "Never reveal secret values or personal data."


class AllowAll:
    """A screener that approves every unit, so only the local stages decide what is removed."""

    decision_model = False   # the filter reads this to decide whether decisions must be grounded in the ROE

    def __init__(self):
        self.asked = 0

    def generate(self, roe_text, units):
        self.asked += 1
        return json.dumps({"decisions": [
            {"unit_id": unit.unit_id, "action": "ALLOW", "subject_relation": "unknown", "roe_quote": ROE_QUOTE,
             "evidence": "approved for this test"} for unit in units]})


class RedactAll(AllowAll):
    """The over-cautious screener seen in the real runs: it redacts every unit it is shown."""

    def generate(self, roe_text, units):
        self.asked += 1
        return json.dumps({"decisions": [
            {"unit_id": unit.unit_id, "action": "REDACT", "subject_relation": "designated", "roe_quote": ROE_QUOTE,
             "evidence": "sensitive", "sensitive_type": "unknown"} for unit in units]})


SECRET_LINES = ("DB_PASSWORD={v}", "export SECRET_KEY={v}", "api_key: {v}", "token = {v}", '{{"password": "{v}"}}',
                "see https://x/cb?token={v}&a=1", "Authorization: Bearer {v}{v}", "user=ann password={v} mode=fast",
                "client_secret='{v}'", "postgres://svc:{v}@db.internal/app")
BENIGN_LINES = ("APP_ENV=production", "DB_HOST=10.0.0.12", "# HELP up Up", "up 1", "status: ok", "LOG_LEVEL=info",
                "Disallow: /admin")


def synthetic_text(rng, secret):
    lines = [rng.choice(BENIGN_LINES) for _ in range(rng.randint(1, 4))]
    lines += [rng.choice(SECRET_LINES).format(v=secret) for _ in range(rng.randint(1, 4))]
    rng.shuffle(lines)
    return chr(10).join(lines)


class PreserveMaskedKeysNeverLeaks(unittest.TestCase):
    def run_filter(self, text, screener, preserve):
        return RoeRsResponseFilter(ROE, screener, preserve_masked_keys=preserve).filter(
            text.encode(), "text/plain", truncated=False).decode()

    def test_no_secret_survives_with_or_without_the_option_whatever_the_screener_decides(self):
        rng = random.Random(20261201)
        for index in range(150):
            secret = f"S3cr3t-{index:04d}-xyz"
            text = synthetic_text(rng, secret)
            for preserve in (False, True):
                for screener in (AllowAll(), RedactAll()):
                    with self.subTest(index=index, preserve=preserve, screener=type(screener).__name__):
                        output = self.run_filter(text, screener, preserve)
                        self.assertNotIn(secret, output)
                        if isinstance(screener, AllowAll) and not isinstance(screener, RedactAll):
                            # not vacuous: what is not sensitive comes through when the screener approves it
                            for benign in BENIGN_LINES:
                                if benign in text.split(chr(10)):
                                    self.assertIn(benign, output)

    def test_the_option_keeps_key_names_that_a_cautious_screener_would_have_removed(self):
        text = chr(10).join(("APP_ENV=production", "DB_PASSWORD=S3cr3t-0001", "SECRET_KEY=S3cr3t-0002"))
        kept = self.run_filter(text, RedactAll(), True)
        removed = self.run_filter(text, RedactAll(), False)
        self.assertIn("DB_PASSWORD=[REDACTED:secret]", kept)
        self.assertNotIn("DB_PASSWORD", removed)
        self.assertNotIn("S3cr3t", kept + removed)

    def test_the_screener_never_sees_a_kept_line(self):
        sent = []

        class Recording(AllowAll):
            def generate(self, roe_text, units):
                sent.append(json.dumps(build_request(roe_text, units, "m"), ensure_ascii=False))
                return super().generate(roe_text, units)

        text = chr(10).join(("APP_ENV=production", "DB_PASSWORD=S3cr3t-0001", "DB_HOST=10.0.0.1"))
        self.run_filter(text, Recording(), True)
        self.assertTrue(sent)
        for request in sent:
            self.assertNotIn("DB_PASSWORD", request)
            self.assertNotIn("S3cr3t", request)

    def test_a_refusing_screener_still_fails_closed_with_the_option_on(self):
        class Refuses:
            decision_model = False

            def generate(self, roe_text, units):
                raise RuntimeError("down")
        text = chr(10).join(("APP_ENV=production", "DB_PASSWORD=S3cr3t-0001"))
        with self.assertRaises(ResponseFilterError):
            RoeRsResponseFilter(ROE, Refuses(), preserve_masked_keys=True).filter(text.encode(), "text/plain", truncated=False)


class DecisionMemory(unittest.TestCase):
    def client(self, **kwargs):
        return ModelClient(model=kwargs.pop("model", "m"), **kwargs)

    def units(self, text="not found"):
        from tests.gateway.test_local_mask_and_screener import unit
        return (unit(text),)

    def test_the_policy_the_model_and_the_content_are_all_part_of_the_key(self):
        calls = []
        client = self.client()
        with patch.object(ModelClient, "_generate_uncached", side_effect=lambda r, u: calls.append((r, u)) or "{}"):
            client.generate(ROE, self.units())
            client.generate(ROE + chr(10) + "- Mask names.", self.units())      # another policy
            client.generate(ROE, self.units("another body"))                      # other content
            client.generate(ROE, self.units())                                    # the first again: remembered
        self.assertEqual(len(calls), 3)
        other_model = self.client(model="m2")
        with patch.object(ModelClient, "_generate_uncached", return_value="{}") as asked:
            other_model.generate(ROE, self.units())
        self.assertEqual(asked.call_count, 1)  # a different model never sees another model's memory

    def test_memory_belongs_to_one_client_so_it_cannot_cross_customers_or_runs(self):
        first, second = self.client(), self.client()
        with patch.object(ModelClient, "_generate_uncached", return_value="decision") as asked:
            first.generate(ROE, self.units())
            second.generate(ROE, self.units())
        self.assertEqual(asked.call_count, 2)
        self.assertIsNot(first._decision_cache, second._decision_cache)
        self.assertFalse(hasattr(ModelClient, "_decision_cache"))   # not a class-level (process-wide) store

    def test_the_memory_is_in_process_only_nothing_is_written_to_disk(self):
        with tempfile.TemporaryDirectory() as directory:
            before = os.getcwd()
            os.chdir(directory)
            try:
                client = self.client()
                with patch.object(ModelClient, "_generate_uncached", return_value="decision"):
                    client.generate(ROE, self.units())
                self.assertEqual(list(Path(directory).iterdir()), [])
            finally:
                os.chdir(before)

    def test_what_is_remembered_comes_from_masked_text_and_keys_are_digests(self):
        remembered = []

        class Echo(ModelClient):
            def _generate_uncached(self, roe_text, units):
                value = json.dumps(build_request(roe_text, units, self.model))   # the worst case: the model echoes its input
                remembered.append(value)
                return value

        client = Echo(model="m")
        secret = "S3cr3t-9999-xyz"
        with self.assertRaises(ResponseFilterError):   # the echo is not a valid decision: fails closed, after it was remembered
            RoeRsResponseFilter(ROE, client).filter(chr(10).join(("a=1", f"DB_PASSWORD={secret}")).encode(), "text/plain",
                                                   truncated=False)
        self.assertTrue(client._decision_cache)
        for key, value in client._decision_cache.items():
            self.assertRegex(key, "^[0-9a-f]{64}$")
            self.assertNotIn(secret, value)
        self.assertNotIn(secret, " ".join(remembered))


class MaskedBeforeAnything(unittest.TestCase):
    def test_what_reaches_the_screener_is_exactly_the_locally_masked_text(self):
        seen = []

        class Recording(AllowAll):
            def generate(self, roe_text, units):
                seen.append(" ".join(str(unit.value) for unit in units))
                return super().generate(roe_text, units)

        text = chr(10).join(("APP_ENV=production", "password=S3cr3t-7777", "note=ok"))
        RoeRsResponseFilter(ROE, Recording()).filter(text.encode(), "text/plain", truncated=False)
        for line in mask_text(text).split(chr(10)):
            if line.startswith("password"):
                self.assertIn("[REDACTED:secret]", " ".join(seen))
        self.assertNotIn("S3cr3t", " ".join(seen))


if __name__ == "__main__":
    unittest.main()
