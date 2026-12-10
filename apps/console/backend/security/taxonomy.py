from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from console.backend.security.cvss import VECTOR

CWE_ID = re.compile(r"CWE-[1-9][0-9]*")
ATTACK_ID = re.compile(r"T[0-9]{4}(\.[0-9]{3})?")


class ScenarioTaxonomy:
    """Which weaknesses (CWE) and ATT&CK techniques each scenario tests, written by a person.

    The mapping lives beside the console, not inside scenario.yaml, because the attacker and gateway controllers reject keys
    they do not know. A malformed id or a scenario naming an id that has no entry fails at load: a wrong link is worse than none.
    """

    def __init__(self, path: Path):
        self.path = path
        self.reload()

    def reload(self) -> None:
        payload = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        reference_path = self.path.with_name("cwe_reference.json")
        overrides_path = self.path.with_name("scenario_cwe_overrides.json")
        reference = json.loads(reference_path.read_text(encoding="utf-8")) if reference_path.exists() else {}
        overrides = json.loads(overrides_path.read_text(encoding="utf-8")) if overrides_path.exists() else {}
        self._cwe_reference: dict[str, dict[str, Any]] = reference.get("weaknesses", {})
        self._cwe_overrides: dict[str, dict[str, Any]] = overrides.get("scenarios", {})
        if self._cwe_overrides and overrides.get("reference_version") != reference.get("version"):
            raise ValueError("scenario CWE overrides and MITRE reference versions differ")
        for scenario, entry in self._cwe_overrides.items():
            ids = entry.get("cwe_ids")
            if not isinstance(ids, list) or not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
                raise ValueError(f"scenario {scenario} has an invalid CWE review")
            if len(ids) != len(set(ids)) or any(key not in self._cwe_reference for key in ids):
                raise ValueError(f"scenario {scenario} names an unknown or duplicate MITRE CWE")
            if ids and entry.get("reference") not in {f"https://cwe.mitre.org/data/definitions/{key[4:]}.html" for key in ids}:
                raise ValueError(f"scenario {scenario} has no matching MITRE reference")
        self._notices: dict[str, str] = payload.get("notices", {})
        self._owasp: dict[str, dict[str, Any]] = payload.get("owasp", {})
        self._cwe: dict[str, dict[str, Any]] = payload.get("cwe", {})
        self._attack: dict[str, dict[str, Any]] = payload.get("attack", {})
        self._scenarios: dict[str, dict[str, list[str]]] = payload.get("scenarios", {})
        self._cwe_attack_heuristics: dict[str, list[str]] = payload.get("cwe_attack_heuristics", {})
        for key in self._cwe:
            if not CWE_ID.fullmatch(key):
                raise ValueError(f"malformed CWE id in catalog: {key}")
        for key, entry in self._cwe.items():
            if entry.get("owasp") is not None and entry["owasp"] not in self._owasp:
                raise ValueError(f"{key} names OWASP category {entry['owasp']}, which has no catalog entry")
        for key, entry in self._cwe.items():
            if entry.get("cvss") is not None and not VECTOR.fullmatch(entry["cvss"]):
                raise ValueError(f"{key} has a malformed CVSS v3.1 vector: {entry['cvss']}")
        for key in self._attack:
            if not ATTACK_ID.fullmatch(key):
                raise ValueError(f"malformed ATT&CK id in catalog: {key}")
        for scenario, links in self._scenarios.items():
            for cwe in links.get("cwe", []):
                if cwe not in self._cwe:
                    raise ValueError(f"scenario {scenario} names {cwe}, which has no catalog entry")
            for technique in links.get("attack", []):
                if technique not in self._attack:
                    raise ValueError(f"scenario {scenario} names {technique}, which has no catalog entry")
        for cwe, techniques in self._cwe_attack_heuristics.items():
            if not CWE_ID.fullmatch(cwe):
                raise ValueError(f"malformed CWE id in cwe_attack_heuristics: {cwe}")
            for technique in techniques:
                if technique not in self._attack:
                    raise ValueError(f"cwe_attack_heuristics names {technique} for {cwe}, which has no catalog entry")

    def for_scenario(self, scenario_id: str) -> dict[str, list[dict[str, Any]]]:
        """Empty lists, not an error, for a scenario nobody has mapped yet: an unmapped scenario is unmeasured, not clean."""
        links = self._scenarios.get(scenario_id, {})
        return {
            "cwe": [self._cwe_entry(key) for key in links.get("cwe", [])],
            "attack": [{"id": key, **self._attack[key]} for key in links.get("attack", [])],
        }

    def for_cwes(self, cwe_ids: list[str]) -> list[dict[str, Any]]:
        """Resolve CWE ids supplied by the assembled scenario catalog."""
        return [self._cwe_entry(key) if key in self._cwe else
                {"id": key, "name": self._cwe_reference.get(key, {}).get("name", key), "cvss": None, "owasp": None,
                 "suspected_attack": self._attack_for_cwe(key)}
                for key in cwe_ids]

    def resolve_cwe_ids(self, scenario_id: str, catalog_ids: list[str]) -> list[str]:
        """The CWE ids of a scenario: a reviewed correction first, then the source catalog, then the bundled taxonomy.

        The bundled taxonomy is what the scenario's links, its Runs' weaknesses and the taxonomy overview already fall back to when the
        catalog names none, so every list of scenarios has to agree with them (JS-001 read CWE-89 in one place and nothing in another).
        A reviewed empty list is still "no weakness": it wins over the fallback.
        """
        entry = self._cwe_overrides.get(scenario_id)
        if entry is not None:
            return list(entry["cwe_ids"])
        return list(catalog_ids or self._scenarios.get(scenario_id, {}).get("cwe", []))

    def has_cwe_override(self, scenario_id: str) -> bool:
        return scenario_id in self._cwe_overrides

    def for_run(self, summary: dict, links: dict) -> dict:
        reported = (summary.get("assessment") or {}).get("findings") or []
        cve_matches = [item for item in ((summary.get("assessment") or {}).get("cve_matches") or []) if isinstance(item, dict)]
        if not reported:
            return {**links, "cwe": [{**item, "reported": False} for item in links["cwe"]]} if summary.get("assessment") is not None else links
        cwes = {}
        for finding in reported:
            if not isinstance(finding, dict):
                continue
            key = finding.get("cwe_id")
            if not isinstance(key, str) or not CWE_ID.fullmatch(key) or (self._cwe_reference and key not in self._cwe_reference):
                continue
            refs = finding.get("evidence_refs")
            affected = finding.get("affected_components")
            recommendation = finding.get("recommendation")
            details = {
                "evidence_refs": refs if isinstance(refs, list) else [],
                "affected_components": affected if isinstance(affected, list) else [],
                "mitigation": [recommendation] if isinstance(recommendation, str) else [],
            }
            vector = finding.get("cvss_vector")
            if not isinstance(vector, str) or not VECTOR.fullmatch(vector):
                vector = None
            # The agent's own OWASP call wins when it gave one; otherwise the maintained CWE catalog's
            # category applies, the same fallback the Run-memory ontology graph already uses for this CWE.
            category = finding.get("owasp_id")
            if not isinstance(category, str) or category not in self._owasp:
                category = self._cwe.get(key, {}).get("owasp")
            entry = cwes.setdefault(key, {
                "id": key, "name": finding.get("title") or finding.get("name") or self._cwe_reference.get(key, {}).get("name", key),
                "reported": True,
                "cvss": vector, "cvss_source": "agent", "cvss_rationale": finding.get("cvss_rationale", ""),
                "owasp": {"id": category, **self._owasp[category]} if category in self._owasp else None,
                "evidence_refs": [], "affected_components": [], "mitigation": [],
                "cve_matches": [item for item in cve_matches if item.get("cwe_id") == key],
                "suspected_attack": self._attack_for_cwe(key),
            })
            if entry["cvss"] is None and vector:
                entry.update(cvss=vector, cvss_rationale=finding.get("cvss_rationale", ""))
            for field, values in details.items():
                entry[field].extend(v for v in values if isinstance(v, str) and v and v not in entry[field])
        planned = [{**item, "reported": False} for item in links["cwe"] if item["id"] not in cwes]
        return {**links, "cwe": list(cwes.values()) + planned}

    def _cwe_entry(self, key: str) -> dict[str, Any]:
        """The CWE with its OWASP Top 10 category resolved; `owasp` is None for a CWE the list does not map."""
        entry = {key_: value for key_, value in self._cwe[key].items() if key_ != "owasp"}
        category = self._cwe[key].get("owasp")
        return {"id": key, **entry, "owasp": {"id": category, **self._owasp[category]} if category else None,
                "suspected_attack": self._attack_for_cwe(key)}

    def _attack_for_cwe(self, cwe_id: str) -> list[dict[str, Any]]:
        """A short, best-guess list of ATT&CK techniques this CWE's own CAPEC attack patterns commonly lead to, for a
        weakness no scenario link or agent-tagged step already names one for. Hand-picked from the CAPEC-to-ATT&CK and
        CWE-to-CAPEC relationships MITRE publishes for each CWE here, not a formal machine-generated crosswalk — good
        enough to point an analyst at the right neighborhood of techniques, never a substitute for one an agent step
        actually observed. Empty for a CWE this catalog has no opinion on, which is "no guess", not "no technique"."""
        return [{"id": tid, **self._attack[tid]} for tid in self._cwe_attack_heuristics.get(cwe_id, []) if tid in self._attack]

    def overview(self) -> dict[str, Any]:
        return {"notices": self._notices, "scenarios": {scenario: self.for_scenario(scenario) for scenario in self._scenarios}}
