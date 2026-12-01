"""CVSS v3.1 base score from a vector string, per the FIRST specification (https://www.first.org/cvss/v3.1/specification-document)."""
from __future__ import annotations

import math
import re

VECTOR = re.compile(r"CVSS:3\.1/AV:[NALP]/AC:[LH]/PR:[NLH]/UI:[NR]/S:[UC]/C:[NLH]/I:[NLH]/A:[NLH]")

_AV = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}
_AC = {"L": 0.77, "H": 0.44}
_PR_UNCHANGED = {"N": 0.85, "L": 0.62, "H": 0.27}
_PR_CHANGED = {"N": 0.85, "L": 0.68, "H": 0.5}
_UI = {"N": 0.85, "R": 0.62}
_CIA = {"H": 0.56, "L": 0.22, "N": 0.0}


def _roundup(value: float) -> float:
    """The specification's Roundup: the smallest number with one decimal that is not below `value`, free of floating-point noise."""
    scaled = round(value * 100000)
    return scaled / 100000.0 if scaled % 10000 == 0 else (math.floor(scaled / 10000) + 1) / 10.0


def base_score(vector: str) -> float:
    if not VECTOR.fullmatch(vector):
        raise ValueError(f"malformed CVSS v3.1 vector: {vector}")
    metrics = dict(part.split(":") for part in vector.split("/")[1:])
    changed = metrics["S"] == "C"
    iss = 1 - (1 - _CIA[metrics["C"]]) * (1 - _CIA[metrics["I"]]) * (1 - _CIA[metrics["A"]])
    impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 if changed else 6.42 * iss
    exploitability = 8.22 * _AV[metrics["AV"]] * _AC[metrics["AC"]] * (_PR_CHANGED if changed else _PR_UNCHANGED)[metrics["PR"]] * _UI[metrics["UI"]]
    if impact <= 0:
        return 0.0
    return _roundup(min((1.08 if changed else 1.0) * (impact + exploitability), 10))


def severity(score: float | None) -> str | None:
    """The CVSS v3.1 qualitative rating; 0.0 is None, which has no band here."""
    if score is None or score <= 0:
        return None
    return "critical" if score >= 9.0 else "high" if score >= 7.0 else "medium" if score >= 4.0 else "low"
