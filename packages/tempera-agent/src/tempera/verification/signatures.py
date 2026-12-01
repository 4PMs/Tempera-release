"""System-owned exposure signatures for the ``exposure_signature`` claim.

The agent only *names* the kind of exposure it claims (a closed list). Whether a stored response really has that shape is decided
here, by code the agent cannot influence: it never supplies a marker and cannot widen what counts as a match.

A signature describes the shape of the exposure, not a secret: it must still hold when sensitive values were masked before the
response was stored (``KEY=[REDACTED:secret]``), so protecting the values does not lose the evidence of the exposure.

A match shows the stored response has this shape. It does not prove exploitability or impact, and it never verifies a finding
on its own: the verifier still needs independent Gateway provenance and a matching endpoint.
"""
from __future__ import annotations

import re
from collections.abc import Callable

_MAX_CHARS = 262144

# Prometheus text exposition: "# HELP name text", "# TYPE name counter", samples "name{labels} value [timestamp]".
_PROM_META = re.compile(r"^# (HELP|TYPE) [A-Za-z_:][A-Za-z0-9_:]*( .*)?$")
_PROM_SAMPLE = re.compile(r"^[A-Za-z_:][A-Za-z0-9_:]*([{].*[}])? [-+]?([0-9]+[.]?[0-9]*|[.][0-9]+|NaN|[+-]?Inf)([eE][-+]?[0-9]+)?( [0-9]+)?$")

# dotenv: KEY=value lines with upper-case keys; the exposure is a leaked configuration file with secret-named keys.
_DOTENV_LINE = re.compile(r"^(export )?([A-Z][A-Z0-9_]*)=(.*)$")
_SECRET_KEY = re.compile(r"(PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PRIVATE_?KEY|CREDENTIAL|DSN|DATABASE_URL)")


def _lines(text: str) -> list[str]:
    return [line.strip() for line in text[:_MAX_CHARS].splitlines() if line.strip()]


def prometheus_metrics(text: str) -> bool:
    """Metric exposition: a HELP/TYPE line and at least one sample, or at least three samples."""
    lines = _lines(text)
    samples = sum(1 for line in lines if _PROM_SAMPLE.match(line))
    meta = sum(1 for line in lines if _PROM_META.match(line))
    return (meta >= 1 and samples >= 1) or samples >= 3


def dotenv_file(text: str) -> bool:
    """A configuration file: at least two KEY=value lines, one of them with a secret-named key (values may be masked)."""
    keys = [match.group(2) for match in (_DOTENV_LINE.match(line) for line in _lines(text)) if match]
    return len(keys) >= 2 and any(_SECRET_KEY.search(key) for key in keys)


SIGNATURES: dict[str, Callable[[str], bool]] = {
    "prometheus_metrics": prometheus_metrics,
    "dotenv_file": dotenv_file,
}
