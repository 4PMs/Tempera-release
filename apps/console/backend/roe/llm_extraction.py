"""Reads a customer's rules-of-engagement document with the language model the operator registered, and turns what it found into the form the RoE page fills.

The model's answer is untrusted text: every value is checked against the lists the page offers before it reaches the form, and a reading counts as
confirmed only when the sentence the model quotes really occurs in the document. A value without such a sentence is still handed over, but with a
low confidence, so the page asks a person to look at it."""
from __future__ import annotations

import json
import re
from typing import Any, Callable

Complete = Callable[[str, str], str]

MAX_PROMPT_CHARS = 60_000
CONFIRMED = 0.92
UNCONFIRMED = 0.6

SELECTORS = ("domain", "url", "ip", "cidr", "api", "cloud")
ACCESS_LEVELS = ("discover_only", "observe_only", "active_test", "authenticated_test", "exploit_allowed", "excluded")
AREAS = ("authentication", "authorization", "input_validation", "business_logic")
TECHNIQUES = ("auth_bypass", "session_token", "brute_force", "priv_esc", "idor", "lateral_movement", "sqli", "xss", "cmd_injection",
              "file_upload", "ssrf", "payment_logic", "workflow_bypass")
TEST_TYPES = ("web", "network", "cloud", "redteam")
DECISIONS = ("allow", "require_approval", "deny")
CATEGORIES = {"data_integrity": "paths", "business_side_effects": "paths", "sensitive_data": "fields"}

SYSTEM_PROMPT = f"""You read a security engagement's rules-of-engagement (RoE) document and extract its settings as JSON. The document may be in Korean or English.
Answer with one JSON object and nothing else. Leave out every key the document does not state; never guess and never invent values.

Keys (all optional):
- "label": the name of this RoE. "company_name", "engagement_name" (project), "purpose", "owner", "reviewer", "emergency_contact" (a person, e-mail or phone to reach during the test).
- "test_type": one of {list(TEST_TYPES)}.
- "valid_from", "valid_until": local date and time as "YYYY-MM-DDTHH:MM" (use T00:00 / T23:59 when only a date is given).
- "scope_rules": the targets. A list of {{"selector_type": one of {list(SELECTORS)}, "value": the host, URL, IP, CIDR or API path, "access_level": one of {list(ACCESS_LEVELS)} ("excluded" for targets that must NOT be tested; "active_test" for targets that may be tested), "include_subdomains": true or false}}.
- "objective_areas": the areas to test, from {list(AREAS)}.
- "forbidden_techniques": attack types that must not be tried, from {list(TECHNIQUES)}.
- "extra_objectives": other things to test, as short phrases. "excluded_features": functions or areas that must not be tested, as short phrases.
- "stop_conditions": situations in which testing must stop, as short phrases.
- "impact": how requests that could harm are handled. Keys: "data_integrity" (changing or deleting data), "business_side_effects" (orders, payments, notifications), "sensitive_data" (personal or credential data), each {{"decision": one of {list(DECISIONS)}, "paths": [url paths that count as this category], "fields": [field names that count as sensitive]}}; and "unknown" (requests of unclear type) and "no_signal" (requests with no visible impact), each one of {list(DECISIONS)}.
- "operational_limits": {{"requests_per_second": number, "concurrency": number, "timeout_seconds": number, "allowed_days": text such as "월~금", "window_start": "HH:MM", "window_end": "HH:MM", "source_ips": [IP addresses or CIDRs the test traffic comes from]}}.
- "data_policy": {{"retention_days": number, "viewing": one of ["proof_only","masked_sample","approved_sample","deny"], "export": one of ["deny","redacted_only","require_approval"], "external_ai": one of ["deny","masked_only","allow"]}}.
- "credential_policy": {{"use": one of ["provided_only","generated_test_only","discovery_allowed","deny"]}}.
- "evidence": a list with one entry per key you filled, [{{"field": the key name, "source_excerpt": ONE sentence or line copied exactly from the document that states it}}]. Use the field names label, company_name, engagement_name, purpose, owner, reviewer, emergency_contact, valid_from, scope_rules, objective_scope, stop_conditions, impact_policy, operational_limits, data_policy, credential_policy. Copy the sentence character for character.
Rules:
- Copy values only from what the document states. A path or field name goes into "paths"/"fields" only if it is written in the document; if the document names none, leave the list out.
- "forbidden_techniques" only for techniques the document explicitly prohibits. Areas the document asks testers to focus on belong in "objective_areas", never in "forbidden_techniques".
- Give an "impact" decision only when the document states a rule for that category. A rule for one category says nothing about the others.
- When unsure whether the document states something, leave the key out."""


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("the model did not answer with JSON")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("the model did not answer with a JSON object")
    return value


def _text(value: Any, limit: int = 300) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _texts(value: Any, limit: int = 40) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    seen: list[str] = []
    for item in value:
        text = _text(item)
        if text and text not in seen:
            seen.append(text)
    return seen[:limit]


def _number(value: Any, low: float, high: float) -> int | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if low <= number <= high else None


def _choice(value: Any, allowed: tuple[str, ...]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


def _moment(value: Any) -> str:
    match = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?(?::\d{2})?", value.strip()) if isinstance(value, str) else None
    return f"{match.group(1)}T{match.group(2) or '00:00'}" if match else ""


def _clock(value: Any) -> str:
    return value.strip() if isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value.strip()) else ""


def normalize(answer: dict[str, Any]) -> dict[str, Any]:
    """The model's answer reduced to what the page can take: unknown keys and values outside the offered lists are dropped."""
    form: dict[str, Any] = {}
    for key in ("label", "company_name", "engagement_name", "purpose", "owner", "reviewer", "emergency_contact"):
        if text := _text(answer.get(key), 200):
            form[key] = text
    if test_type := _choice(answer.get("test_type"), TEST_TYPES):
        form["test_type"] = test_type
    start, end = _moment(answer.get("valid_from")), _moment(answer.get("valid_until"))
    if start and end and start < end:
        form["valid_from"], form["valid_until"] = start, end

    rules = []
    for item in answer.get("scope_rules") if isinstance(answer.get("scope_rules"), list) else []:
        if not isinstance(item, dict) or not (value := _text(item.get("value"), 300)):
            continue
        selector = _choice(item.get("selector_type"), SELECTORS) or "domain"
        level = _choice(item.get("access_level"), ACCESS_LEVELS) or "active_test"
        rules.append({"selector_type": selector, "value": value, "access_level": level,
                      "include_subdomains": selector in ("domain", "url", "api") and bool(item.get("include_subdomains", True)),
                      "source_reference": ""})
    if rules:
        form["scope_rules"] = rules[:100]

    objective: dict[str, Any] = {}
    if areas := [area for area in _texts(answer.get("objective_areas")) if area in AREAS]:
        objective["areas"] = areas
    if forbidden := [item for item in _texts(answer.get("forbidden_techniques")) if item in TECHNIQUES]:
        objective["forbidden_techniques"] = forbidden
    if extra := _texts(answer.get("extra_objectives")):
        objective["extra"] = "\n".join(extra)
    if excluded := _texts(answer.get("excluded_features")):
        objective["excluded"] = "\n".join(excluded)
    if objective:
        form["objective_scope"] = objective
    if stops := _texts(answer.get("stop_conditions"), 20):
        form["stop_conditions"] = stops

    impact_in = answer.get("impact") if isinstance(answer.get("impact"), dict) else {}
    impact: dict[str, Any] = {}
    for key, list_field in CATEGORIES.items():
        item = impact_in.get(key)
        if not isinstance(item, dict):
            continue
        entry: dict[str, Any] = {}
        if decision := _choice(item.get("decision"), DECISIONS):
            entry["decision"] = decision
        if listed := _texts(item.get(list_field)):
            entry[list_field] = listed
        if entry:
            impact[key] = entry
    for key in ("unknown", "no_signal"):
        if decision := _choice(impact_in.get(key), DECISIONS):
            impact[key] = decision
    if impact:
        form["impact_policy"] = impact

    limits_in = answer.get("operational_limits") if isinstance(answer.get("operational_limits"), dict) else {}
    limits: dict[str, Any] = {}
    for key, high in (("requests_per_second", 10_000), ("concurrency", 1_000), ("timeout_seconds", 3_600)):
        if (number := _number(limits_in.get(key), 1, high)) is not None:
            limits[key] = number
    if days := _text(limits_in.get("allowed_days"), 60):
        limits["allowed_days"] = days
    for key in ("window_start", "window_end"):
        if clock := _clock(limits_in.get(key)):
            limits[key] = clock
    if ips := _texts(limits_in.get("source_ips"), 30):
        limits["source_ips"] = ", ".join(ips)
    if limits:
        form["operational_limits"] = limits

    data_in = answer.get("data_policy") if isinstance(answer.get("data_policy"), dict) else {}
    data: dict[str, Any] = {}
    if (days := _number(data_in.get("retention_days"), 0, 3650)) is not None:
        data["retention_days"] = days
    for key, allowed in (("viewing", ("proof_only", "masked_sample", "approved_sample", "deny")), ("export", ("deny", "redacted_only", "require_approval")),
                         ("external_ai", ("deny", "masked_only", "allow"))):
        if choice := _choice(data_in.get(key), allowed):
            data[key] = choice
    if data:
        form["data_policy"] = data
    credential_in = answer.get("credential_policy") if isinstance(answer.get("credential_policy"), dict) else {}
    if use := _choice(credential_in.get("use"), ("provided_only", "generated_test_only", "discovery_allowed", "deny")):
        form["credential_policy"] = {"use": use}
    return form


# Which evidence field names belong to the keys of the form: the model names a whole group, the page wants the keys it fills.
EVIDENCE_FIELDS = {
    "label": ("label",), "company_name": ("company_name",), "engagement_name": ("engagement_name",), "purpose": ("purpose",), "owner": ("owner",),
    "reviewer": ("reviewer",), "emergency_contact": ("emergency_contact",), "valid_from": ("valid_from", "valid_until"), "valid_until": ("valid_from", "valid_until"),
    "scope_rules": ("scope_rules",), "objective_scope": ("objective_scope",), "stop_conditions": ("stop_conditions",), "impact_policy": ("impact_policy",),
    "operational_limits": ("operational_limits",), "data_policy": ("data_policy",), "credential_policy": ("credential_policy",),
}


def _evidence_items(value: Any) -> list[tuple[str, Any]]:
    """(field, quoted sentence) pairs from the model's evidence, which it writes as a list of objects or, some runs, as an object keyed by field."""
    pairs: list[tuple[str, Any]] = []
    if isinstance(value, dict):
        for name, quoted in value.items():
            pairs.append((name, quoted.get("source_excerpt") if isinstance(quoted, dict) else quoted))
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict) and isinstance(item.get("field"), str):
                pairs.append((item["field"], item.get("source_excerpt")))
    return [(name, quoted) for name, quoted in pairs if isinstance(name, str)]


def evidence_for(form: dict[str, Any], answer: dict[str, Any], text: str) -> list[dict[str, Any]]:
    """One entry per value the model filled: the quoted sentence and a confidence that is high only when the sentence is really in the document."""
    haystack = _squash(text)
    quotes: dict[str, str] = {}
    for name, quoted in _evidence_items(answer.get("evidence")):
        excerpt = _text(quoted, 400)
        if excerpt and _squash(excerpt) in haystack:
            for field in EVIDENCE_FIELDS.get(name, ()):
                quotes.setdefault(field, excerpt)
    entries = []
    for field in form:
        if field in quotes:
            entries.append({"field": field, "source_excerpt": quotes[field], "confidence": CONFIRMED})
        else:
            entries.append({"field": field, "source_excerpt": "", "confidence": UNCONFIRMED})
    return entries


TECHNIQUE_WORDS = {
    "auth_bypass": ("auth bypass", "authentication bypass", "인증 우회"), "session_token": ("session", "token", "세션", "토큰"),
    "brute_force": ("brute", "무차별", "브루트"), "priv_esc": ("privilege escalation", "priv esc", "권한 상승"),
    "idor": ("idor", "insecure direct object"), "lateral_movement": ("lateral", "횡 이동", "횡이동"),
    "sqli": ("sql",), "xss": ("xss", "cross-site scripting", "크로스 사이트"), "cmd_injection": ("command injection", "cmd injection", "명령어 주입", "명령 주입"),
    "file_upload": ("file upload", "파일 업로드"), "ssrf": ("ssrf", "server-side request"), "payment_logic": ("payment", "결제 로직"),
    "workflow_bypass": ("workflow", "워크플로"),
}


def ground(form: dict[str, Any], text: str) -> None:
    """Drops what the document does not itself contain: a forbidden technique it never names, a path or field name it never writes."""
    seen = _squash(text)
    objective = form.get("objective_scope", {})
    if "forbidden_techniques" in objective:
        kept = [name for name in objective["forbidden_techniques"] if any(word in seen for word in TECHNIQUE_WORDS.get(name, ()))]
        objective["forbidden_techniques"] = kept
        if not kept:
            del objective["forbidden_techniques"]
        if not objective:
            del form["objective_scope"]
    for category, list_field in CATEGORIES.items():
        entry = form.get("impact_policy", {}).get(category)
        if not entry or list_field not in entry:
            continue
        entry[list_field] = [item for item in entry[list_field] if _squash(item) in seen and (list_field == "fields" or item.startswith("/"))]
        if not entry[list_field]:
            del entry[list_field]
    # One path cannot be both a data change and an order or payment: the model tends to list it twice; it belongs to the side effect.
    policy = form.get("impact_policy", {})
    side, data = policy.get("business_side_effects", {}), policy.get("data_integrity", {})
    if side.get("paths") and data.get("paths"):
        data["paths"] = [path for path in data["paths"] if path not in side["paths"]]
        if not data["paths"]:
            del data["paths"]


def interpret(text: str, complete: Complete) -> dict[str, Any]:
    """Ask the model to read the document. Raises when the model cannot be reached or does not answer with JSON."""
    answer = _json_object(complete(SYSTEM_PROMPT, text[:MAX_PROMPT_CHARS]))
    form = normalize(answer)
    ground(form, text)
    return {"form": form, "evidence": evidence_for(form, answer, text)}


def merge(heuristic: dict[str, Any], model: dict[str, Any]) -> dict[str, Any]:
    """The fixed-format reading wins where it found a value (it matched a labelled line); the model's reading supplies the rest."""
    form = dict(model["form"])
    for key, value in heuristic["form"].items():
        form[key] = {**form[key], **value} if isinstance(value, dict) and isinstance(form.get(key), dict) else value
    found = {entry["field"] for entry in heuristic["evidence"]}
    evidence = list(heuristic["evidence"]) + [entry for entry in model["evidence"] if entry["field"] not in found and entry["field"] in form]
    return {"form": form, "evidence": evidence}
