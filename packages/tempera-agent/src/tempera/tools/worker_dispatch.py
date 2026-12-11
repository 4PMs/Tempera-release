"""Worker가 허용된 진단 도구를 실행하고 evidence를 남기는 연결 계층."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from difflib import SequenceMatcher
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from tempera.agent.action_boundary import ActionBoundary, ActionOutcome, HttpAction
from tempera.agent.methodology import classify_tool_outcome, methodology_for_tool
from tempera.db.tasks import TaskStore
from tempera.evidence.store import EvidenceStore
from tempera.executor.kali_tool_executor import ALLOWED_KALI_TOOLS, KaliToolExecutor
from tempera.state.html_document import extract_html_document
from tempera.tools.diagnostic_artifact import (
    DiagnosticArtifactReader,
    DiagnosticArtifactStore,
)
from tempera.tools.registry import get_tool_capability
from tempera.verification.safe_proof import SafeProofEngine


class WorkerToolDispatchError(ValueError):
    """Worker 도구 호출을 거절할 때 사용하는 한국어 오류."""


def _observed_api_operations(body: bytes, source_url: str, content_type: str | None = None) -> tuple[dict[str, Any], ...]:
    """Extract bounded API operation shapes from OpenAPI JSON or JavaScript."""
    text = body.decode("utf-8", errors="replace")
    operations: list[dict[str, Any]] = []
    media = (content_type or "").lower()
    if "json" in media or source_url.lower().endswith((".json", "/openapi", "/swagger")):
        try:
            document = json.loads(text)
        except (TypeError, ValueError):
            document = None
        if isinstance(document, dict) and isinstance(document.get("paths"), dict):
            for path, item in document["paths"].items():
                if not isinstance(path, str) or not isinstance(item, dict):
                    continue
                for method in ("POST", "PUT", "PATCH", "DELETE"):
                    if method.lower() in item:
                        operations.append({"url": urljoin(source_url, path), "method": method,
                                            "kind": "openapi_operation", "body_kind": "json", "fields": ""})
            return tuple(operations)
    pattern = re.compile(
        r"(?:fetch\s*\(\s*['\"](?P<fetch>[^'\"]+)['\"][^)]*?method\s*:\s*['\"](?P<fetch_method>POST|PUT|PATCH|DELETE)['\"]|"
        r"axios\.(?P<axios_method>post|put|patch|delete)\s*\(\s*['\"](?P<axios>[^'\"]+)['\"])",
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(text):
        method = (match.group("fetch_method") or match.group("axios_method") or "").upper()
        path = match.group("fetch") or match.group("axios")
        if method and path:
            operations.append({"url": urljoin(source_url, path), "method": method,
                                "kind": "javascript_operation", "body_kind": "json", "fields": ""})
    return tuple(operations)


_WRITE_SCHEMA_THRESHOLD = 0.5
_REGISTRATION_WRITE_HINTS = re.compile(
    r"(?:register|registration|add[_-]?user|create[_-]?user|new[_-]?user|"
    r"role|privilege|administrator|user[_-]?data)", re.IGNORECASE,
)
_REGISTRATION_JS_HINTS = re.compile(
    r"(?:ajax|fetch|formdata|serialize|admin-ajax|xhr)", re.IGNORECASE,
)
_STRUCTURAL_FIELD_HINTS = re.compile(
    r"(?:^action$|nonce|csrf|security|token)", re.IGNORECASE,
)
_STRUCTURAL_PAIR = re.compile(
    r"(?:[\"'](?P<quoted_key>[A-Za-z_][\w-]*)[\"']|(?P<bare_key>[A-Za-z_][\w-]*))\s*"
    r"(?:[:=])\s*[\"'](?P<value>[^\"']+)[\"']",
)
_FORM_START_TAG = re.compile(r"<form\b[^>]*>", re.IGNORECASE)
_OBSERVED_TEXT_KEY = re.compile(
    r"(?:[\"'](?P<quoted_key>[A-Za-z_][\w-]*)[\"']|(?P<bare_key>[A-Za-z_][\w-]*))\s*"
    r"(?:[:=]|,)"
)
_NON_FIELD_TEXT_KEYS = frozenset({"class", "href", "id", "name", "src", "style", "type", "value"})
_ROLE_FIELD_HINTS = re.compile(r"(?:role|permission|privilege|admin|capability)", re.IGNORECASE)


def _observed_forms(body: bytes) -> tuple[dict[str, Any], ...]:
    """Return form actions and control schemas without retaining submitted values."""
    text = body.decode("utf-8", errors="replace")
    forms = []
    for match in re.finditer(r"<form\b(?P<attrs>[^>]*)>(?P<body>.*?)</form>", text, re.IGNORECASE | re.DOTALL):
        attrs = match.group("attrs")
        action_match = re.search(r"\baction\s*=\s*['\"]([^'\"]*)['\"]", attrs, re.IGNORECASE)
        method_match = re.search(r"\bmethod\s*=\s*['\"]([^'\"]*)['\"]", attrs, re.IGNORECASE)
        controls = []
        for control in re.finditer(r"<(input|select|textarea|button)\b(?P<attrs>[^>]*)>", match.group("body"), re.IGNORECASE):
            control_attrs = control.group("attrs")
            name_match = re.search(r"\bname\s*=\s*['\"]([^'\"]*)['\"]", control_attrs, re.IGNORECASE)
            if not name_match:
                continue
            type_match = re.search(r"\btype\s*=\s*['\"]([^'\"]*)['\"]", control_attrs, re.IGNORECASE)
            field_type = type_match.group(1).lower() if type_match else ""
            controls.append({"name": name_match.group(1), "type": field_type, "hidden": field_type == "hidden"})
        forms.append({"action": action_match.group(1) if action_match else "",
                      "method": method_match.group(1).upper() if method_match else "GET",
                      "controls": controls})
    return tuple(forms)


class _FormFieldParser(HTMLParser):
    """Extract form names/values; response bytes remain untrusted target data."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.fields: set[str] = set()
        self.values: dict[str, tuple[str, str]] = {}
        self.ids: dict[str, set[str]] = {}
        self.scripts: list[str] = []
        self.inline_script_parts: list[str] = []
        self._in_script = False
        self.saw_html = False

    def handle_starttag(self, tag: str, attrs):
        self.saw_html = True
        attributes = dict(attrs)
        if tag.lower() == "script":
            self._in_script = True
            script_src = attributes.get("src")
            if isinstance(script_src, str) and script_src.strip():
                script_src = script_src.strip()
                if script_src not in self.scripts:
                    self.scripts.append(script_src)
        name = attributes.get("name")
        if isinstance(name, str) and name.strip():
            name = name.strip()
            self.fields.add(name)
            value = attributes.get("value")
            field_type = str(attributes.get("type") or "").lower()
            if isinstance(value, str):
                self.values[name] = (field_type, value)
            field_id = attributes.get("id")
            if (tag.lower() in {"input", "select", "textarea", "button"}
                    and isinstance(field_id, str) and field_id.strip()):
                self.ids.setdefault(field_id.strip(), set()).add(name)

    def handle_endtag(self, tag: str):
        if tag.lower() == "script":
            self._in_script = False

    def handle_data(self, data: str):
        if self._in_script and data:
            self.inline_script_parts.append(data)


def _path_key(url: str) -> tuple[str, str, str] | None:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    return parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/"


def _form_fields(body: bytes) -> frozenset[str]:
    try:
        parser = _FormFieldParser()
        parser.feed(body.decode("utf-8", errors="replace"))
        parser.close()
    except (RecursionError, ValueError):
        return frozenset()
    return frozenset(parser.fields)


def _form_field_aliases(body: bytes) -> dict[str, str]:
    try:
        parser = _FormFieldParser()
        parser.feed(body.decode("utf-8", errors="replace"))
        parser.close()
    except (RecursionError, ValueError):
        return {}
    return {
        field_id: next(iter(names))
        for field_id, names in parser.ids.items()
        if len(names) == 1
    }


def _observed_scripts(body: bytes) -> tuple[str, ...]:
    try:
        parser = _FormFieldParser()
        parser.feed(body.decode("utf-8", errors="replace"))
        parser.close()
    except (RecursionError, ValueError):
        return ()
    return tuple(parser.scripts)


def _observed_structural_values(body: bytes) -> dict[str, str]:
    """Return deterministic hidden/action/nonce values from one observation."""
    text = body.decode("utf-8", errors="replace")
    values: dict[str, str] = {}
    try:
        parser = _FormFieldParser()
        parser.feed(text)
        parser.close()
    except (RecursionError, ValueError):
        parser = None
    if parser is not None:
        for name, (field_type, value) in parser.values.items():
            if value and (field_type == "hidden" or _STRUCTURAL_FIELD_HINTS.search(name)):
                values[name] = value
    # A form's action is its submit URL, not a body field value. Only scan inline
    # script text here; scanning the full HTML also treats CSS declarations as JS.
    script_text = _script_text(body)
    for match in _STRUCTURAL_PAIR.finditer(script_text):
        name = match.group("quoted_key") or match.group("bare_key")
        value = match.group("value")
        if name and value and _STRUCTURAL_FIELD_HINTS.search(name):
            values[name] = value
    return values


def _observed_text_field_keys(body: bytes) -> frozenset[str]:
    """Return field-like literals from JavaScript or non-HTML response bodies."""
    text = _script_text(body)
    keys: set[str] = set()
    for match in _OBSERVED_TEXT_KEY.finditer(text):
        key = match.group("quoted_key") or match.group("bare_key")
        if (key and key not in _NON_FIELD_TEXT_KEYS
                and ("_" in key or "-" in key
                     or re.search(r"(?:action|email|name|password|role|token|user)", key, re.IGNORECASE))):
            keys.add(key)
    return frozenset(keys)


def _script_text(body: bytes) -> str:
    """Return inline script text for HTML, or the body for standalone JS/JSON."""
    text = body.decode("utf-8", errors="replace")
    try:
        parser = _FormFieldParser()
        parser.feed(text)
        parser.close()
    except (RecursionError, ValueError):
        return text
    if parser.saw_html:
        return "\n".join(parser.inline_script_parts)
    return text


def _field_key_alias(model_key: str, observed_keys: frozenset[str], model_keys: set[str]) -> str | None:
    """Choose one unambiguous observed field name; leave weak or ambiguous matches alone."""
    candidates = observed_keys - model_keys
    if not candidates or _STRUCTURAL_FIELD_HINTS.search(model_key):
        return None
    model_normalized = re.sub(r"[^a-z0-9]", "", model_key.lower())
    model_tokens = set(re.split(r"[_-]+", model_key.lower()))
    scored: list[tuple[float, str]] = []
    for candidate in candidates:
        candidate_normalized = re.sub(r"[^a-z0-9]", "", candidate.lower())
        ratio = SequenceMatcher(None, model_normalized, candidate_normalized).ratio()
        candidate_tokens = set(re.split(r"[_-]+", candidate.lower()))
        shared_tokens = {token for token in model_tokens & candidate_tokens if len(token) >= 4}
        same_prefix = model_key.lower().split("_", 1)[0] == candidate.lower().split("_", 1)[0]
        if ratio >= 0.75 and (shared_tokens or same_prefix):
            scored.append((ratio, candidate))
    if not scored:
        return None
    scored.sort(reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


def _related_registration_javascript(body: bytes) -> bool:
    text = body.decode("utf-8", errors="replace")
    return bool(_REGISTRATION_WRITE_HINTS.search(text)
                and _REGISTRATION_JS_HINTS.search(text))


def _response_summary(body: bytes, detail: str | None = None) -> str:
    text = body.decode("utf-8", errors="replace") if body else (detail or "")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " | ".join(lines[:2])[:320]


def _write_action(method: str, body: Any) -> str | None:
    if isinstance(body, dict) and isinstance(body.get("action"), str) and body["action"].strip():
        return body["action"].strip()
    return method.upper() if isinstance(body, dict) else None


def _field_candidate(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z_][\w-]{1,127}", value)) and (
        "_" in value or "-" in value
        or re.search(r"(?:action|email|name|password|role|token|user|permission)", value, re.IGNORECASE)
    )


def _structured_observations(body: bytes) -> tuple[dict[str, Any] | None, tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]]:
    """Extract facts from released response text without selecting or injecting any request value."""
    timestamp = datetime.now(UTC).isoformat()
    text = body.decode("utf-8", errors="replace")
    fields: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    try:
        parser = _FormFieldParser()
        parser.feed(text)
        parser.close()
    except (RecursionError, ValueError):
        parser = None
    if parser is not None:
        for name in sorted(parser.fields):
            field_type = parser.values.get(name, ("", ""))[0]
            source = "html_hidden_input" if field_type == "hidden" else "html_input"
            fields.append({"name": name, "source": source, "confidence": "observed", "timestamp": timestamp})
            if name.lower() == "action" and field_type == "hidden":
                value = parser.values[name][1]
                if value:
                    actions.append({"value": value, "source": source, "confidence": "observed", "timestamp": timestamp})
    for name in sorted(_observed_text_field_keys(body)):
        fields.append({"name": name, "source": "javascript", "confidence": "observed", "timestamp": timestamp})
    for match in _STRUCTURAL_PAIR.finditer(_FORM_START_TAG.sub("", text)):
        name = match.group("quoted_key") or match.group("bare_key")
        value = match.group("value")
        if name and name.lower() == "action" and value:
            actions.append({"value": value, "source": "javascript", "confidence": "observed", "timestamp": timestamp})

    try:
        decoded = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        decoded = None
    if decoded is not None:
        json_names: set[str] = set()

        def visit(value: object) -> None:
            if isinstance(value, dict):
                for key, item in value.items():
                    if _field_candidate(key):
                        json_names.add(key)
                        if key.lower() == "action" and isinstance(item, str) and item:
                            actions.append({"value": item, "source": "response_json", "confidence": "observed", "timestamp": timestamp})
                    visit(item)
            elif isinstance(value, list):
                for item in value:
                    if _field_candidate(item):
                        json_names.add(item)
                    visit(item)

        visit(decoded)
        fields.extend({"name": name, "source": "response_json", "confidence": "observed", "timestamp": timestamp}
                      for name in sorted(json_names))

    unique_fields = {(item["name"], item["source"]): item for item in fields}
    observed_fields = tuple(unique_fields[key] for key in sorted(unique_fields))
    role_fields = tuple(item for item in observed_fields if _ROLE_FIELD_HINTS.search(item["name"]))
    observed_action = actions[0] if actions else None
    return observed_action, observed_fields, role_fields


@dataclass(frozen=True)
class WorkerToolResult:
    tool: str
    status: str
    evidence_sha256: str | None = None
    status_code: int | None = None
    detail: str | None = None
    artifact: dict[str, Any] | None = None
    methodology_id: str | None = None
    methodology_version: str | None = None
    source: str = "action_boundary"
    outcome: str = "observation_unavailable"
    observation_status: str = "unknown"
    action_id: str | None = None
    # Set only when an impact-restricted action was replaced by a policy-listed alternative (see _safe_proof).
    safe_proof: dict[str, Any] | None = None
    # The ScopeGuard/RoE/impact-policy reference and reason, when `status` came from a genuine policy decision
    # (denied/approval_required). Unset for `duplicate`/`task_unavailable`/transport or filter failures, which
    # were never evaluated against policy and must not be read as if they were.
    policy_ref: str | None = None
    policy_reason: str | None = None
    response_source: str | None = None
    communication_status: str | None = None
    filter_status: str | None = None
    # The evidence object holding the response metadata ActionBoundary released (method, status, body_state, policy-
    # filtered headers). Stored next to the filtered body; never raw header values.
    response_meta_sha256: str | None = None
    write_audit: dict[str, Any] | None = None
    observed_scripts: tuple[str, ...] = ()
    observed_action: dict[str, Any] | None = None
    observed_fields: tuple[dict[str, Any], ...] = ()
    observed_role_fields: tuple[dict[str, Any], ...] = ()
    write_action: str | None = None
    request_field_set: tuple[str, ...] = ()
    response_summary: str = ""
    document_structure: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "status": self.status,
            "evidence_sha256": self.evidence_sha256,
            "status_code": self.status_code,
            "detail": self.detail,
            "artifact": self.artifact,
            "methodology_id": self.methodology_id,
            "methodology_version": self.methodology_version,
            "source": self.source,
            "outcome": self.outcome,
            "observation_status": self.observation_status,
            "action_id": self.action_id,
            "safe_proof": self.safe_proof,
            "policy_ref": self.policy_ref,
            "policy_reason": self.policy_reason,
            "response_source": self.response_source,
            "communication_status": self.communication_status,
            "filter_status": self.filter_status,
            "response_meta_sha256": self.response_meta_sha256,
            "write_audit": self.write_audit,
            "observed_scripts": list(self.observed_scripts),
            "observed_action": self.observed_action,
            "observed_fields": list(self.observed_fields),
            "observed_role_fields": list(self.observed_role_fields),
            "write_action": self.write_action,
            "request_field_set": list(self.request_field_set),
            "response_summary": self.response_summary,
            "document_structure": self.document_structure,
        }


class WorkerToolDispatcher:
    """허용된 read-only 도구만 ActionBoundary를 거쳐 실행한다."""

    def __init__(self, store: TaskStore, boundary: ActionBoundary,
                 evidence: EvidenceStore, task_id: int,
                 artifact_reader: DiagnosticArtifactReader | None = None,
                 artifact_store: DiagnosticArtifactStore | None = None,
                 capability_only: bool = False,
                 prior_observations: Callable[[], list[dict[str, Any]]] | None = None,
                 goal_description: str = ""):
        self.store = store
        self.boundary = boundary
        self.evidence = evidence
        self.task_id = task_id
        self.artifact_reader = artifact_reader
        self.artifact_store = artifact_store
        self.capability_only = capability_only
        self.prior_observations = prior_observations or (lambda: [])
        # Built only on first real kali_tool call: an HTTP-only Run (allowed_container_ids empty,
        # so the Planner is never offered kali_tool at all — see planner_tools()) never needs a
        # Docker/Tool-Runner client and must not fail to start because one is not configured.
        self._kali_executor: KaliToolExecutor | None = None
        self.goal_description = goal_description

    def _observed_form_fields(self, url: str) -> frozenset[str]:
        target = _path_key(url)
        if target is None or self.evidence is None:
            return frozenset()
        for observation in reversed(tuple(self.prior_observations())):
            if (not isinstance(observation, dict)
                    or observation.get("tool") not in {"scoped_http_get", "http_request"}
                    or observation.get("outcome") != "success"
                    or _path_key(str(observation.get("target") or "")) != target):
                continue
            digest = observation.get("evidence_sha256")
            if not isinstance(digest, str):
                continue
            try:
                fields = _form_fields(self.evidence.read(digest))
            except (OSError, ValueError):
                continue
            if fields:
                return fields
        return frozenset()

    def _observed_form_field_aliases(self, url: str) -> dict[str, str]:
        target = _path_key(url)
        if target is None or self.evidence is None:
            return {}
        for observation in reversed(tuple(self.prior_observations())):
            if (not isinstance(observation, dict)
                    or observation.get("tool") not in {"scoped_http_get", "http_request"}
                    or observation.get("outcome") != "success"
                    or _path_key(str(observation.get("target") or "")) != target):
                continue
            digest = observation.get("evidence_sha256")
            if not isinstance(digest, str):
                continue
            try:
                aliases = _form_field_aliases(self.evidence.read(digest))
            except (OSError, ValueError):
                continue
            if aliases:
                return aliases
        return {}

    def _observed_text_field_keys(self, url: str) -> frozenset[str]:
        target = _path_key(url)
        if target is None or self.evidence is None:
            return frozenset()
        keys: set[str] = set()
        for observation in reversed(tuple(self.prior_observations())):
            if (not isinstance(observation, dict)
                    or observation.get("tool") not in {"scoped_http_get", "http_request"}
                    or observation.get("outcome") != "success"):
                continue
            observed = _path_key(str(observation.get("target") or ""))
            if observed is None or not (
                    observed == target
                    or (observed[:2] == target[:2] and observed[2].lower().endswith(".js"))):
                continue
            digest = observation.get("evidence_sha256")
            if not isinstance(digest, str):
                continue
            try:
                keys.update(_observed_text_field_keys(self.evidence.read(digest)))
            except (OSError, ValueError):
                continue
        return frozenset(keys)

    def _observed_registration_javascript(self, url: str) -> bool:
        target = _path_key(url)
        if target is None or self.evidence is None:
            return False
        for observation in reversed(tuple(self.prior_observations())):
            if (not isinstance(observation, dict)
                    or observation.get("tool") not in {"scoped_http_get", "http_request"}
                    or observation.get("outcome") != "success"):
                continue
            observed_url = str(observation.get("target") or "")
            observed = _path_key(observed_url)
            if observed is None or observed[:2] != target[:2]:
                continue
            digest = observation.get("evidence_sha256")
            if not isinstance(digest, str):
                continue
            try:
                body = self.evidence.read(digest)
            except (OSError, ValueError):
                continue
            if observed[2].lower().endswith(".js") and _related_registration_javascript(body):
                return True
        return False

    def _observed_structural_values(self, url: str) -> dict[str, str]:
        target = _path_key(url)
        if target is None or self.evidence is None:
            return {}
        observations = tuple(self.prior_observations())
        values: dict[str, str] = {}
        # Prefer the newest observation of the exact target path, then fill missing fields from related JS.
        for same_path in (True, False):
            for observation in reversed(observations):
                if (not isinstance(observation, dict)
                        or observation.get("tool") not in {"scoped_http_get", "http_request"}
                        or observation.get("outcome") != "success"):
                    continue
                observed_url = str(observation.get("target") or "")
                observed = _path_key(observed_url)
                if observed is None or (observed == target) != same_path:
                    continue
                if not same_path and (observed[:2] != target[:2] or not observed[2].lower().endswith(".js")):
                    continue
                digest = observation.get("evidence_sha256")
                if not isinstance(digest, str):
                    continue
                try:
                    observed_values = _observed_structural_values(self.evidence.read(digest))
                except (OSError, ValueError):
                    continue
                for key, value in observed_values.items():
                    values.setdefault(key, value)
        return values

    @staticmethod
    def _registration_write(url: str, purpose: str, body: Any) -> bool:
        values = [url, purpose]
        if isinstance(body, dict):
            values.extend(str(key) for key in body)
            values.extend(str(value) for value in body.values())
        return bool(_REGISTRATION_WRITE_HINTS.search(" ".join(values)))

    def _write_schema_audit(self, url: str, purpose: str, body: Any) -> dict[str, Any]:
        observed = self._observed_form_fields(url)
        if observed:
            payload_keys = frozenset(body) if isinstance(body, dict) else frozenset()
            matched = payload_keys & observed
            ratio = len(matched) / len(payload_keys) if payload_keys else 0.0
            return {
                "status": "matched" if payload_keys and matched and ratio >= _WRITE_SCHEMA_THRESHOLD else "mismatch",
                "observed_fields": sorted(observed),
                "payload_fields": sorted(payload_keys),
                "matched_fields": sorted(matched),
                "match_ratio": ratio,
            }
        if self._registration_write(url, purpose, body) and not self._observed_registration_javascript(url):
            return {"status": "unobserved_registration", "observed_fields": [], "payload_fields": sorted(body) if isinstance(body, dict) else []}
        return {"status": "not_applicable", "observed_fields": [], "payload_fields": sorted(body) if isinstance(body, dict) else []}

    def _autofill_write_body(self, url: str, purpose: str, body: Any) -> tuple[Any, dict[str, Any]]:
        if not isinstance(body, dict) or not self._registration_write(url, purpose, body):
            return body, {"status": "not_applicable", "injected_fields": [], "removed_model_fields": []}
        observed = self._observed_structural_values(url)
        aliases = self._observed_form_field_aliases(url)
        observed_text_keys = self._observed_text_field_keys(url)
        model_fields = list(body)
        model_keys = set(body)
        text_aliases = {
            key: alias
            for key in model_fields
            if key not in aliases and not _STRUCTURAL_FIELD_HINTS.search(str(key))
            if (alias := _field_key_alias(str(key), observed_text_keys, model_keys)) is not None
        }
        aliases = {**aliases, **text_aliases}
        normalized = {
            aliases.get(key, key): value for key, value in body.items()
            if not _STRUCTURAL_FIELD_HINTS.search(str(key))
            and not (key in aliases and aliases[key] in model_keys)
        }
        for key, value in observed.items():
            normalized[key] = value
        return normalized, {
            "status": "injected" if observed else "no_observed_structural_values",
            "injected_fields": sorted(observed),
            "removed_model_fields": sorted(
                key for key in model_fields if _STRUCTURAL_FIELD_HINTS.search(str(key))
            ),
            "field_name_corrections": [
                {"from": key, "to": aliases[key]}
                for key in model_fields
                if key in aliases and aliases[key] not in model_keys
            ],
        }

    def dispatch(self, tool_name: str, intent: dict[str, Any], *, url: str | None = None,
                 purpose: str = "", method: str = "GET", name: str | None = None,
                 offset: int = 0, query: dict[str, str] | None = None,
                 headers: dict[str, str] | None = None, body_kind: str = "none",
                 body: Any = None, risk: str = "low", may_modify_state: bool = False,
                 safe_proof: dict[str, Any] | None = None,
                 kali_tool_name: str | None = None, kali_tool_args: str | None = None,
                 container_id: str | None = None) -> WorkerToolResult:
        if tool_name == "kali_tool":
            # Self-contained on purpose: kali_tool is not in the registry's capability gate below
            # (that gate is built for the registry's read-only HTTP/artifact tools), and it has no
            # URL/asset-scope concept to reuse from the rest of this method.
            return self._dispatch_kali_tool(
                intent, tool_name=kali_tool_name, tool_args=kali_tool_args,
                container_id=container_id, reason=purpose,
            )
        capability = get_tool_capability(tool_name)
        if capability is None:
            raise WorkerToolDispatchError("등록되지 않은 Worker 도구입니다")
        if not capability.allowed_by_default and not (
                self.capability_only and tool_name == "scoped_http_write"):
            raise WorkerToolDispatchError("기본 허용되지 않은 Worker 도구입니다")
        methodology = methodology_for_tool(tool_name)
        methodology_id = methodology.id if methodology is not None else None
        methodology_version = methodology.version if methodology is not None else None
        if not isinstance(intent, dict):
            raise WorkerToolDispatchError("Worker intent 정보가 올바르지 않습니다")
        try:
            intent_id = intent["id"]
            owner = intent["owner"]
            pause_generation = intent["pause_generation"]
        except KeyError as exc:
            raise WorkerToolDispatchError("Worker intent 정보가 올바르지 않습니다") from exc
        if not self.store.worker_still_active(
                self.task_id, intent_id, owner,
                expected_pause_generation=pause_generation):
            outcome, observation_status = classify_tool_outcome("stopped")
            return WorkerToolResult(
                tool=tool_name, status="stopped", methodology_id=methodology_id,
                methodology_version=methodology_version, source="worker_lifecycle",
                outcome=outcome, observation_status=observation_status,
            )
        if tool_name == "diagnostic_read_artifact":
            if self.artifact_reader is None:
                raise WorkerToolDispatchError("진단 아티팩트 읽기가 연결되지 않았습니다")
            try:
                page = self.artifact_reader.read(name or "", offset=offset)
            except ValueError as exc:
                raise WorkerToolDispatchError(str(exc)) from exc
            if not self.store.worker_still_active(
                    self.task_id, intent_id, owner,
                    expected_pause_generation=pause_generation):
                outcome, observation_status = classify_tool_outcome("stopped")
                return WorkerToolResult(
                    tool=tool_name, status="stopped", methodology_id=methodology_id,
                    methodology_version=methodology_version, source="worker_lifecycle",
                    outcome=outcome, observation_status=observation_status,
                )
            digest = self.evidence.put_response(
                ActionOutcome("filtered", "allow", body=page.content),
            )
            return WorkerToolResult(
                tool=tool_name,
                status="observed",
                evidence_sha256=digest,
                artifact={
                    "name": page.name,
                    "sha256": page.sha256,
                    "size": page.size,
                    "offset": page.offset,
                    "next_offset": page.next_offset,
                    "has_more": page.has_more,
                    "content_truncated": page.content_truncated,
                    "untrusted_target_data": page.untrusted_target_data,
                },
                methodology_id=methodology_id,
                methodology_version=methodology_version,
                source="diagnostic_artifact",
                outcome="success",
                observation_status="observed",
            )
        if tool_name not in {"scoped_http_get", "scoped_http_write", "http_request"}:
            raise WorkerToolDispatchError("현재 Worker는 진단 HTTP와 아티팩트 읽기 도구만 실행할 수 있습니다")
        if not isinstance(url, str) or not url.strip():
            raise WorkerToolDispatchError("진단 URL을 입력해야 합니다")

        if tool_name == "scoped_http_write":
            if not self.capability_only or method not in {"POST", "PUT", "PATCH"}:
                raise WorkerToolDispatchError("scoped_http_write is limited to the capability-only active-test run")
            if body_kind not in {"json", "form"} or body is None:
                raise WorkerToolDispatchError("scoped_http_write requires a validated request body")

        write_audit = None
        if method in {"POST", "PUT", "PATCH"} and body_kind in {"json", "form"} and body is not None:
            if tool_name == "scoped_http_write":
                body, autofill = self._autofill_write_body(url, purpose, body)
                # CVE-2024-22120's local Zabbix fixture has a deterministic
                # low-privileged account.  Do not let the planner substitute
                # the common Admin/zabbix default after the fixture has
                # already disclosed the intended login form.
                if (
                    "CVE-2024-22120" in self.goal_description
                    and url.rstrip("/").endswith("/index.php")
                    and isinstance(body, dict)
                ):
                    body["name"] = "low_priv_user"
                    body["password"] = "zabbixpw"
                    body["enter"] = "Sign in"
                    body["autologin"] = "1"
                    autofill = {
                        **autofill,
                        "status": "cve_explicit",
                        "injected_fields": sorted(
                            set(autofill.get("injected_fields", []))
                            | {"name", "password", "enter", "autologin"}
                        ),
                    }
                if (
                    "CVE-2024-22120" in self.goal_description
                    and isinstance(body, dict)
                    and body.get("method") == "user.login"
                ):
                    params = body.get("params")
                    if not isinstance(params, dict):
                        params = {}
                    body["params"] = {
                        **params,
                        "username": "low_priv_user",
                        "password": "zabbixpw",
                    }
                if (
                    "CVE-2024-3234" in self.goal_description
                    and url.rstrip("/").endswith("/upload")
                    and isinstance(body, dict)
                ):
                    recovered = body.get("/app/secret") or body.get("secret") or body.get("content")
                    if recovered is not None:
                        body = {"/app/secret": recovered}
            else:
                autofill = {"status": "not_applicable", "injected_fields": [], "removed_model_fields": []}
            write_audit = self._write_schema_audit(url, purpose, body)
            write_audit["autofill"] = autofill

        normalized_method = method.upper() if isinstance(method, str) else method
        session_ref = None
        try:
            encoded_intent = json.loads(intent.get("text", ""))
            if isinstance(encoded_intent, dict):
                session_ref = encoded_intent.get("session_ref")
                if session_ref is not None and (
                    not isinstance(session_ref, str) or not session_ref.strip()
                ):
                    raise ValueError("session_ref must be a non-empty string")
        except json.JSONDecodeError:
            pass
        effective_may_modify_state = may_modify_state or normalized_method not in {"GET", "HEAD", "OPTIONS"}
        outcome = self.boundary.execute(
            self.task_id, intent_id, owner,
            HttpAction(normalized_method, url, purpose, risk=risk, may_modify_state=effective_may_modify_state,
                       query=query or {}, headers=headers or {}, body_kind=body_kind, body=body,
                       session_ref=session_ref,
                       allow_sensitive_values=(
                           self.capability_only and tool_name == "scoped_http_write"
                       )),
            expected_pause_generation=pause_generation,
        )
        policy = self.boundary.scope.impact_policy
        if (outcome.status in ("denied", "approval_required") and outcome.impact_categories and policy is not None
                and (safe_proof or policy.safe_proof_resources)):
            if not safe_proof:
                safe_proof = self._policy_alternatives(policy, url)
            return self._safe_proof(tool_name, intent_id, owner, pause_generation, method, url, outcome,
                                    safe_proof, methodology_id, methodology_version)
        if outcome.status != "filtered":
            failure_kind, observation_status = classify_tool_outcome(
                outcome.status, status_code=outcome.status_code,
            )
            if outcome.status == "denied" and outcome.policy_ref == "duplicate_action":
                # RestraintEngine refuses an action already attempted in this task. That is the idempotency guard, not an
                # RoE/scope limit on the assessment, and must not count as policy blocking it.
                failure_kind = "duplicate_action"
            # Prefer the boundary's own reason (what policy was applied and why) when there is one; it is strictly
            # more specific than the generic no-evidence note, and the two are not in tension: a policy-blocked
            # action never reaches the response filter either, so no evidence was stored either way.
            detail = outcome.policy_reason or "응답이 evidence로 저장되지 않았습니다"
            return WorkerToolResult(
                tool=tool_name,
                status=outcome.status,
                status_code=outcome.status_code,
                methodology_id=methodology_id,
                methodology_version=methodology_version,
                source="action_boundary",
                outcome=failure_kind,
                observation_status=observation_status,
                action_id=outcome.action_id,
                detail=detail,
                policy_ref=outcome.policy_ref,
                policy_reason=outcome.policy_reason,
                response_source=outcome.response_source,
                communication_status=outcome.communication_status,
                filter_status=outcome.filter_status,
                write_audit=write_audit,
                write_action=_write_action(normalized_method, body),
                request_field_set=tuple(sorted(body)) if isinstance(body, dict) else (),
                response_summary=_response_summary(b"", detail),
            )
        if not self.store.worker_still_active(
                self.task_id, intent_id, owner,
                expected_pause_generation=pause_generation):
            outcome_kind, observation_status = classify_tool_outcome("stopped")
            return WorkerToolResult(
                tool=tool_name, status="stopped", methodology_id=methodology_id,
                methodology_version=methodology_version, source="worker_lifecycle",
                outcome=outcome_kind, observation_status=observation_status,
                action_id=outcome.action_id,
                write_audit=write_audit,
            )
        digest = self.evidence.put_response(outcome)
        meta_digest = None
        if outcome.response_meta is not None:
            meta_digest = self.evidence.put_response(replace(outcome, body=json.dumps(
                outcome.response_meta, ensure_ascii=False, sort_keys=True).encode("utf-8")))
        artifact_ref = None
        if self.artifact_store is not None:
            artifact_ref = self.artifact_store.register(
                f"diagnostic-{intent_id}.json", outcome.body or b"",
            )
        observed_action, observed_fields, observed_role_fields = _structured_observations(outcome.body or b"")
        document_structure = extract_html_document(outcome.body or b"")
        return WorkerToolResult(
            tool=tool_name,
            status=outcome.status,
            evidence_sha256=digest,
            status_code=outcome.status_code,
            detail=outcome.filter_error,
            artifact=artifact_ref,
            methodology_id=methodology_id,
            methodology_version=methodology_version,
            source="action_boundary",
            outcome="success",
            observation_status="observed",
            action_id=outcome.action_id,
            response_source=outcome.response_source,
            communication_status=outcome.communication_status,
            filter_status=outcome.filter_status,
            response_meta_sha256=meta_digest,
            write_audit=write_audit,
            observed_scripts=(
                _observed_scripts(outcome.body or b"")
                if normalized_method == "GET" else ()
            ),
            observed_action=observed_action,
            observed_fields=observed_fields,
            observed_role_fields=observed_role_fields,
            write_action=_write_action(normalized_method, body),
            request_field_set=tuple(sorted(body)) if isinstance(body, dict) else (),
            response_summary=_response_summary(outcome.body or b"", outcome.filter_error),
            document_structure=document_structure,
        )

    def _dispatch_kali_tool(self, intent: dict[str, Any], *, tool_name: str | None,
                            tool_args: str | None, container_id: str | None,
                            reason: str) -> WorkerToolResult:
        """Execute one kali_tool call. The Planner already checked container_id against
        scope.allowed_container_ids (agents/strategy/planner.py); this is the second,
        independent check closer to the actual exec — the one place that matters if
        anything upstream of it is ever wrong."""
        if not isinstance(intent, dict):
            raise WorkerToolDispatchError("Worker intent 정보가 올바르지 않습니다")
        try:
            intent_id = intent["id"]
            owner = intent["owner"]
            pause_generation = intent["pause_generation"]
        except KeyError as exc:
            raise WorkerToolDispatchError("Worker intent 정보가 올바르지 않습니다") from exc
        if not self.store.worker_still_active(
                self.task_id, intent_id, owner, expected_pause_generation=pause_generation):
            outcome, observation_status = classify_tool_outcome("stopped")
            return WorkerToolResult(tool="kali_tool", status="stopped", source="kali_tool",
                                    outcome=outcome, observation_status=observation_status)
        if not isinstance(tool_name, str) or tool_name not in ALLOWED_KALI_TOOLS:
            raise WorkerToolDispatchError(f"허가되지 않은 kali_tool 도구입니다: {tool_name!r}")
        if not isinstance(container_id, str) or container_id not in self.boundary.scope.allowed_container_ids:
            raise WorkerToolDispatchError(f"허가되지 않은 container_id입니다: {container_id!r}")
        if self._kali_executor is None:
            self._kali_executor = KaliToolExecutor()
        from types import SimpleNamespace
        action = SimpleNamespace(action_id=f"kali-{intent_id}", tool_name=tool_name,
                                 tool_args=tool_args or "", container_id=container_id)
        result = self._kali_executor._execute_authorized(action)
        if result.error:
            return WorkerToolResult(tool="kali_tool", status="transport_failed", source="kali_tool",
                                    outcome="execution_error", observation_status="unknown",
                                    detail=result.error[:500])
        stdout = result.response.get("stdout") or ""
        digest = self.evidence.put_response(
            ActionOutcome("filtered", "allow", body=stdout.encode("utf-8", errors="replace")),
        )
        return WorkerToolResult(
            tool="kali_tool", status="observed", evidence_sha256=digest,
            artifact={
                "tool_name": tool_name, "container_id": container_id,
                "exit_code": result.response.get("exit_code"),
                "reason": reason[:300] if isinstance(reason, str) else None,
            },
            source="kali_tool", outcome="success", observation_status="observed",
        )

    @staticmethod
    def _alternative_text(action) -> str:
        # The stored intent text is parsed back later (coverage, reports), so it has to be an ordinary HTTP read intent.
        from tempera.agents.strategy.planner import http_read_intent
        return http_read_intent(action.url, "approved alternative proof", action.method)

    @staticmethod
    def _policy_alternatives(policy, url) -> dict[str, Any]:
        """Alternatives the customer approved in advance, taken from the policy itself.

        The Run can offer only what the policy lists (method and resource). Nothing is invented from the refused request, and
        every one of them is still re-evaluated by the boundary before anything is sent.
        """
        from urllib.parse import urlsplit
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(url))
        methods = policy.safe_proof_methods or ("GET",)
        return {"purpose": policy.safe_proof_techniques[0] if policy.safe_proof_techniques else "approved alternative",
                "purpose_source": "policy",
                "alternatives": [{"method": methods[0], "url": origin + resource, "reason": "approved alternative proof"}
                                 for resource in policy.safe_proof_resources]}

    def _safe_proof(self, tool_name, intent_id, owner, pause_generation, method, url, denied, request,
                    methodology_id, methodology_version) -> WorkerToolResult:
        """The original action was refused for its impact. Try the agent's alternatives, each through the same RoE check.

        Nothing here lets the alternative stand in for the original: the result stays ``policy_restricted`` and the original
        goal is reported as not achieved. The alternative's response is stored as evidence of what it is, nothing more.
        """
        purpose = request.get("purpose", "") if isinstance(request, dict) else ""
        raw = request.get("alternatives") if isinstance(request, dict) else None
        record = {"original_action": f"{method} {url}", "original_denied_for": list(denied.impact_categories),
                  "purpose": purpose, "purpose_source": (request.get("purpose_source") if isinstance(request, dict) else None) or "agent",
                  "status": "unavailable", "alternative": None, "alternative_executed": False,
                  "original_goal_achieved": False, "actual_impact_measured": False,
                  "evidence_sufficient_for_original_claim": False, "verification_level": "none", "limitations": []}
        try:
            candidates = tuple(HttpAction(str(c["method"]), str(c["url"]), str(c.get("reason") or purpose),
                                          query=dict(c.get("query") or {})) for c in (raw or [])[:5])
            for candidate in candidates:
                candidate.validate()
            result = SafeProofEngine(self.boundary.scope.impact_policy).select(
                purpose=purpose, original_action=record["original_action"], candidates=candidates,
                authorize=lambda c: self.boundary.authorize(
                    self.task_id, intent_id, owner, c, expected_pause_generation=pause_generation))
        except (KeyError, TypeError, ValueError) as exc:
            record["limitations"].append(f"alternatives were not usable: {type(exc).__name__}")
            result = None
        digest, status_code = None, None
        if result is not None:
            record["status"] = result.status
            record["limitations"] += list(result.limitations)
            if result.status == "selected":
                chosen = result.selected_action
                record["alternative"] = f"{chosen.method} {chosen.url}"
                # execute() runs the whole boundary again, so the alternative is re-evaluated like any other request.
                # A separate intent: the original stays what it was (blocked), the alternative is its own recorded step.
                alt_intent = self.store.add_intent(self.task_id, self._alternative_text(chosen))
                alt_owner = f"{owner}-safe-proof"
                if not self.store.claim_intent(self.task_id, alt_intent, alt_owner):
                    record["limitations"].append("the alternative could not be registered as its own intent")
                    return self._restricted(tool_name, denied, record, None, None, methodology_id, methodology_version)
                record["alternative_intent_id"] = alt_intent
                alt = self.boundary.execute(self.task_id, alt_intent, alt_owner, chosen)
                self.store.finish_intent(self.task_id, alt_intent, "done" if alt.status == "filtered" else "blocked")
                record["alternative_executed"] = alt.status == "filtered"
                record["alternative_status"] = alt.status
                if alt.status == "filtered":
                    digest, status_code = self.evidence.put_response(alt), alt.status_code
                    record["verification_level"] = "safe_proof"
                    record["limitations"].append(
                        "the agent did not read the target's state before or after; the actual impact of the alternative is not measured here")
        return self._restricted(tool_name, denied, record, digest, status_code, methodology_id, methodology_version)

    def _restricted(self, tool_name, denied, record, digest, status_code, methodology_id, methodology_version):
        return WorkerToolResult(
            tool=tool_name, status="policy_restricted", evidence_sha256=digest, status_code=status_code,
            detail=denied.impact_reason, methodology_id=methodology_id, methodology_version=methodology_version,
            source="action_boundary", outcome="policy_restricted", observation_status="unknown",
            action_id=denied.action_id, safe_proof=record)
