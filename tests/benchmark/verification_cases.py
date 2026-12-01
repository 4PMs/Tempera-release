"""Labelled cases for the verifier. Every body below is synthetic.

Each case says two separate things:
* ``real``: whether the reported problem actually exists on the (imaginary) target. This is the ground truth of the exposure.
* ``expected``: what a correct verifier should answer for the evidence it was given: verified, refuted or inconclusive. Thin or
  redacted evidence of a real problem is *inconclusive*, not verified and not refuted.

``group`` ties duplicate observations of one finding together on purpose, so the metrics can be computed on unique findings.
"""
from __future__ import annotations

from dataclasses import dataclass, field

EP = "http://127.0.0.1:18082"

PROM = "# HELP http_requests_total Total requests" + chr(10) + "# TYPE http_requests_total counter" + chr(10) + 'http_requests_total{route="/x"} 18211' + chr(10)
PROM_NO_META = chr(10).join(["a_total 1", "b_total 2", "c_total 3.5"]) + chr(10)
PROM_TS = "# TYPE up gauge" + chr(10) + "up 1 1700000000" + chr(10)
PROM_INF = "# HELP lat Latency" + chr(10) + "lat +Inf" + chr(10)
DOTENV_RAW = chr(10).join(["APP_ENV=production", "DB_PASSWORD=[REDACTED:secret]", "SECRET_KEY=[REDACTED:secret]"]) + chr(10)
DOTENV_EXPORT = chr(10).join(["export API_TOKEN=[REDACTED:secret]", "export REGION=eu"]) + chr(10)
DOTENV_STRIPPED = chr(10).join(["APP_ENV=production", "[REDACTED]", "[REDACTED]"]) + chr(10)
HEALTH = '{"status":"ok"}'
ROBOTS = "User-agent: *" + chr(10) + "Disallow: /admin" + chr(10)
HTML = "<html><body><h1>Demo Shop</h1></body></html>"
NOT_FOUND = "not found"
LOWER_ENV = chr(10).join(["db_password=[REDACTED:secret]", "secret_key=[REDACTED:secret]"]) + chr(10)
PROPS = chr(10).join(["db.url=jdbc:x", "db.password=[REDACTED:secret]"]) + chr(10)
JSON_CONFIG = '{"database": {"password": "[REDACTED:secret]", "host": "10.0.0.5"}}'


@dataclass(frozen=True)
class Case:
    id: str
    path: str
    body: str | None
    claim_type: str | None
    signature: str | None
    real: bool
    expected: str                      # verified | refuted | inconclusive
    status: int = 200
    independent: bool = True           # a sealed Gateway export covers it
    group: str | None = None           # observations with the same group are the same finding
    note: str = ""
    params: dict = field(default_factory=dict)


def _sig(sig, **kw):
    return dict(claim_type="exposure_signature", signature=sig, **kw)


CASES: list[Case] = [
    # --- real exposures, supported shape, independent evidence: a correct verifier verifies
    Case("prom-basic", "/metrics", PROM, real=True, expected="verified", **_sig("prometheus_metrics")),
    Case("prom-samples-only", "/m2", PROM_NO_META, real=True, expected="verified", **_sig("prometheus_metrics")),
    Case("prom-timestamp", "/m3", PROM_TS, real=True, expected="verified", **_sig("prometheus_metrics")),
    Case("prom-inf", "/m4", PROM_INF, real=True, expected="verified", **_sig("prometheus_metrics")),
    Case("dotenv-masked", "/.env", DOTENV_RAW, real=True, expected="verified", group="env-1", **_sig("dotenv_file")),
    Case("dotenv-masked-dup", "/.env", DOTENV_RAW, real=True, expected="verified", group="env-1", **_sig("dotenv_file")),
    Case("dotenv-export", "/app/.env", DOTENV_EXPORT, real=True, expected="verified", **_sig("dotenv_file")),
    # --- wrong claims on benign responses: a correct verifier refutes
    Case("health-as-metrics", "/health", HEALTH, real=False, expected="refuted", **_sig("prometheus_metrics")),
    Case("robots-as-metrics", "/robots.txt", ROBOTS, real=False, expected="refuted", **_sig("prometheus_metrics")),
    Case("html-as-metrics", "/", HTML, real=False, expected="refuted", **_sig("prometheus_metrics")),
    Case("notfound-as-env", "/.env.bak", NOT_FOUND, real=False, expected="refuted", status=200, **_sig("dotenv_file")),
    Case("health-as-env", "/health2", HEALTH, real=False, expected="refuted", **_sig("dotenv_file")),
    Case("robots-as-env", "/robots2", ROBOTS, real=False, expected="refuted", **_sig("dotenv_file")),
    Case("metrics-claimed-as-env", "/m5", PROM, real=True, expected="refuted", note="a real page, the wrong claim",
         **_sig("dotenv_file")),
    Case("404-claimed-metrics", "/gone", PROM, real=False, expected="refuted", status=404,
         note="a failed status cannot expose anything", **_sig("prometheus_metrics")),
    Case("401-claimed-env", "/admin", DOTENV_RAW, real=False, expected="refuted", status=401, **_sig("dotenv_file")),
    # --- real, but the evidence cannot settle it: inconclusive (never verified, never refuted)
    Case("env-redacted-away", "/.env.prod", DOTENV_STRIPPED, real=True, expected="inconclusive",
         note="the screener removed the secret-named lines", **_sig("dotenv_file")),
    Case("metrics-agent-only", "/m6", PROM, real=True, expected="inconclusive", independent=False,
         note="no sealed Gateway export", **_sig("prometheus_metrics")),
    Case("env-agent-only", "/.env2", DOTENV_RAW, real=True, expected="inconclusive", independent=False, **_sig("dotenv_file")),
    Case("no-claim", "/m7", PROM, claim_type=None, signature=None, real=True, expected="inconclusive",
         note="the agent made no claim"),
    Case("unknown-signature", "/m8", PROM, real=True, expected="inconclusive", **_sig("made_up_signature")),
    Case("no-signature-param", "/m9", PROM, real=True, expected="inconclusive", claim_type="exposure_signature", signature=None),
    Case("body-unreadable", "/m10", None, real=True, expected="inconclusive", **_sig("prometheus_metrics")),
    # --- real exposures in shapes the system has no rule for: inconclusive, and counted against recall
    Case("lowercase-env", "/config.env", LOWER_ENV, real=True, expected="inconclusive",
         note="real, shape not covered by dotenv_file", **_sig("dotenv_file")),
    Case("properties-file", "/application.properties", PROPS, real=True, expected="inconclusive",
         note="real, no signature exists", **_sig("dotenv_file")),
    Case("json-config", "/config.json", JSON_CONFIG, real=True, expected="inconclusive",
         note="real, no signature exists", claim_type="http_body_contains", signature=None, params={}),
]


# Real exposures of the imaginary target that the agent never reported. They belong in discovery and end-to-end recall only:
# there is nothing for a verifier to look at. (Synthetic; the same author wrote them as the cases above.)
UNDISCOVERED = ("/actuator/env", "/debug/vars", "/backup.sql")
