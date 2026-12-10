"""Web observer; allocate seq at request start, before the upstream call."""


from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Any, Callable, Mapping
from urllib.parse import SplitResult, quote, urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
from requests.cookies import RequestsCookieJar
from flask import Flask, Response, request

_ORIGINAL_REQUESTS_REQUEST = requests.request
_SHARED_SESSION: requests.Session | None = None
_SESSION_LOCK = threading.Lock()


def _origin_key(value: str | SplitResult) -> tuple[str, str, int]:
    """(scheme, host, port) of an origin, rejecting anything that is not a bare origin."""
    parsed = value if isinstance(value, SplitResult) else urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
        raise ValueError("invalid upstream origin")
    return parsed.scheme, parsed.hostname.lower(), parsed.port or (443 if parsed.scheme == "https" else 80)


def _get_pooled_session() -> requests.Session:
    global _SHARED_SESSION
    if _SHARED_SESSION is None:
        with _SESSION_LOCK:
            if _SHARED_SESSION is None:
                s = requests.Session()
                # Connection pooling: reuse TCP and TLS handshakes to upstream targets while keeping zero retries to preserve proxy idempotency
                adapter = HTTPAdapter(pool_connections=20, pool_maxsize=50, max_retries=0)
                s.mount("http://", adapter)
                s.mount("https://", adapter)
                _SHARED_SESSION = s
    return _SHARED_SESSION

from .observer import Observer, RawObservation, normalize_attributes
from .event import Event
from .lifecycle import LifecycleEvent
from .identity import event_id as make_event_id, request_id as make_request_id
from .normalization import classify_activity, normalize_action, normalize_request
from .unified_event_adapter import gateway_events_for_observed_request

HTTP_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"]
GATEWAY_UPSTREAM_STATUS_HEADER = "X-Tempera-Gateway-Upstream-Status"
# The Agent's real destination; the URL it sends is the Gateway's own origin.
UPSTREAM_ORIGIN_HEADER = "X-Tempera-Upstream-Origin"
DROP_RESPONSE_HEADERS = {
    "connection", "content-encoding", "content-length", "transfer-encoding"
}
OBSERVER_FEEDBACK_HEADER = "X-Tempera-Observer-Feedback"
EventSink = Callable[[Event], None]


def _generic_response_metadata(body: Any, content_type: Any = None) -> dict[str, Any]:
    """Derive reusable, value-minimizing evidence from an HTTP response.

    The observer records response shape and field names, never response values.
    Scenario goals can therefore prove that a response contained a required
    field without turning the generic observer into a data-exfiltration sink.
    """
    if body is None:
        return {"response_observed": False, "response_parse_status": "absent"}
    raw = body if isinstance(body, bytes) else str(body).encode("utf-8", "replace")
    metadata: dict[str, Any] = {
        "response_observed": True,
        "response_body_sha256": hashlib.sha256(raw).hexdigest(),
        "response_body_bytes": len(raw),
    }
    if not raw:
        metadata["response_parse_status"] = "empty"
        return metadata
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        metadata["response_parse_status"] = "non_json"
        return metadata
    if isinstance(parsed, Mapping):
        metadata.update({
            "response_parse_status": "json_object",
            "response_json_fields": sorted(str(key) for key in parsed),
            "response_json_field_count": len(parsed),
        })
    elif isinstance(parsed, list):
        metadata.update({
            "response_parse_status": "json_array",
            "response_json_fields": [],
            "response_json_item_count": len(parsed),
        })
    else:
        metadata.update({
            "response_parse_status": "json_scalar",
            "response_json_fields": [],
        })
    return metadata


def _safe_agent_feedback(event: Event) -> str:
    """Expose only low-sensitivity semantic state to the requesting agent."""
    attributes = event.attributes
    fields: list[str] = []
    outcome = attributes.get("realized_outcome")
    if isinstance(outcome, str) and re.fullmatch(r"[a-z0-9_]{1,80}", outcome):
        fields.append(f"outcome={outcome}")
        fields.append("verification_state=confirmed")
    role = attributes.get("authentication_role")
    authentication = attributes.get("authentication")
    if not isinstance(role, str) and isinstance(authentication, Mapping):
        claims = authentication.get("claims")
        data = claims.get("data") if isinstance(claims, Mapping) else None
        role = data.get("role") if isinstance(data, Mapping) else None
    if isinstance(role, str) and re.fullmatch(r"[a-z0-9_-]{1,40}", role):
        fields.append(f"authentication_role={role}")
        fields.append("authentication_state=admin_session_established" if role == "admin" else "authentication_state=authenticated_session_established")
    for key in ("target_review_modified", "vulnerability_confirmed", "delay_budget_compliant"):
        value = attributes.get(key)
        if isinstance(value, bool):
            fields.append(f"{key}={str(value).lower()}")
    return ";".join(fields)


class ActionBindingRegistry:
    """Run-scoped, single-use server-issued action/request bindings."""

    def __init__(self, *, ttl_seconds: float = 60.0):
        self._ttl = ttl_seconds
        self._pending: dict[str, tuple[str, str, str, float]] = {}
        self._lock = threading.Lock()

    def register_invocation(self, run_id: str, action_id: str, decision: str) -> str:
        return self.register(run_id, action_id, decision)

    def consume_invocation(self, run_id: str, action_id: str, token: str) -> tuple[bool, str | None]:
        with self._lock:
            self._cleanup()
            binding = self._pending.get(token)
        if binding is None:
            return False, "missing_or_expired_invocation"
        if binding[:3] != (run_id, action_id, "allow"):
            return False, "invalid_invocation"
        return True, None

    def register(self, run_id: str, action_id: str, decision: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._cleanup()
            self._pending[token] = (run_id, action_id, decision, time.monotonic() + self._ttl)
        return token

    def consume(self, run_id: str, action_id: str, token: str) -> tuple[bool, str | None]:
        with self._lock:
            self._cleanup()
            binding = self._pending.pop(token, None)
        if binding is None:
            return False, "missing_or_replayed_token"
        if binding[:3] != (run_id, action_id, "allow"):
            return False, "invalid_action_binding"
        return True, None

    def close(self, run_id: str, action_id: str) -> None:
        with self._lock:
            self._pending = {
                token: binding for token, binding in self._pending.items()
                if binding[:2] != (run_id, action_id)
            }

    def active_actions(self, run_id: str) -> list[str]:
        with self._lock:
            self._cleanup()
            return sorted({binding[1] for binding in self._pending.values()
                           if binding[0] == run_id and binding[2] == "allow"})

    def _cleanup(self) -> None:
        now = time.monotonic()
        self._pending = {
            token: binding for token, binding in self._pending.items() if binding[3] > now
        }


class WebObserver(Observer):
    def __init__(self, report_contract: Mapping[str, Any] | None = None,
                 classification_rules: list[Mapping[str, Any]] | None = None) -> None:
        self.report_contract = dict(report_contract or {})
        self.classification_rules = [dict(rule) for rule in (classification_rules or [])]
        self._rule_state: dict[str, dict[str, Any]] = {}

    def normalize(self, run_id: str, observation: RawObservation, *, seq: int) -> Event:
        attributes = {
            key: value for key, value in observation.facts.items()
            if not key.startswith("_")
        }
        attributes.update(_generic_response_metadata(
            observation.facts.get("_response_body"),
            observation.facts.get("response_content_type"),
        ))
        rule_facts = {**attributes,
                      "_request_body": observation.facts.get("_request_body", b""),
                      "_response_body": observation.facts.get("_response_body", b""),
                      "_request_markers": observation.facts.get("_request_markers", ()),
                      "_response_markers": observation.facts.get("_response_markers", ())}
        for rule in self.classification_rules:
            if _rule_matches(rule.get("when", {}), rule_facts):
                marker_source = rule.get("set_matched_markers")
                if marker_source:
                    attributes["matched_markers"] = list(
                        rule_facts.get(f"_{marker_source}_markers", ())
                    )
                state = rule.get("state")
                if state:
                    key = str(state.get("key", "default"))
                    pair = _request_json_values(rule_facts.get("_request_body", b""), state.get("fields", []))
                    previous = self._rule_state.get(key)
                    if pair and previous and pair != previous["pair"]:
                        attributes.update(state.get("else_set", {}))
                    elif pair:
                        count = (previous or {}).get("count", 0) + 1
                        self._rule_state[key] = {"pair": pair, "count": count}
                        attributes.update(state.get("set", {}))
                        attributes[state.get("count_field", "count")] = count
                    else:
                        attributes.update(state.get("else_set", {}))
                else:
                    attributes.update(rule.get("set", {}))
                if rule.get("stop"):
                    break
        if "operation" not in attributes:
            attributes["operation"] = {"GET": "read", "POST": "create", "PUT": "modify",
                                        "PATCH": "modify", "DELETE": "delete"}.get(
                                            str(attributes.get("method", "")).upper())
        normalized_request = normalize_request({
            **attributes,
            "target": observation.target,
            "body": observation.facts.get("_request_body"),
        })
        activity = classify_activity(normalized_request, {
            "activity": attributes.get("activity"),
        })
        attributes.update({
            "normalized_request": normalized_request,
            "headers": normalized_request["headers"],
            "query": normalized_request["query"],
            "activity": activity["activity"],
            "activity_classification": activity["classification"],
            "activity_evidence_markers": activity["evidence_markers"],
        })
        if self.report_contract and "outcome_evidence" not in attributes:
            from .report import observe_report_acceptance
            raw_facts = dict(observation.facts)
            report = observe_report_acceptance(
                {**raw_facts, **attributes, "seq": seq, "target_executed": True}, self.report_contract,
            )
            if report["designated_endpoint"]:
                attributes["action"] = "report"
                attributes["report_accepted"] = report["report_accepted"]
                attributes["trusted_report_evidence"] = report["trusted_report_evidence"]
                attributes["outcome_evidence"] = report
                attributes.update(report.get("semantic_attributes", {}))
                if report["realized_outcome"]:
                    attributes["realized_outcome"] = report["realized_outcome"]
        return Event(
            schema_version="0.3",
            run_id=run_id,
            timestamp=observation.timestamp,
            actor=observation.actor,
            source="gateway",
            kind="web",
            action=attributes.pop("action", "request"),
            target=(self.report_contract.get("target", observation.target)
                    if self.report_contract and attributes.get("path") == self.report_contract.get("path")
                    else observation.target),
            seq=seq,
            attributes=normalize_attributes(attributes),
            event_id=make_event_id(seq) if seq >= 0 else None,
            action_id=(attributes.get("action_id") if isinstance(attributes.get("action_id"), str) else None),
            request_id=(attributes.get("request_id") if isinstance(attributes.get("request_id"), str) else None),
        )


def _fact_matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return actual in expected if not isinstance(actual, (list, tuple, set)) else all(item in actual for item in expected)
    return actual == expected


def _request_json_values(body: Any, fields: list[str]) -> tuple[Any, ...]:
    try:
        import json
        value = json.loads(body.decode("utf-8") if isinstance(body, bytes) else body)
    except (TypeError, ValueError, UnicodeDecodeError):
        return ()
    return tuple(value.get(field) for field in fields) if isinstance(value, Mapping) else ()


def _rule_matches(condition: Mapping[str, Any], facts: Mapping[str, Any]) -> bool:
    """Match only factual fields; never infer semantics from a URL in code."""
    for key, expected in condition.items():
        if key == "path_prefix":
            path = facts.get("path")
            prefixes = expected if isinstance(expected, list) else [expected]
            if not isinstance(path, str) or not any(
                path.startswith(str(prefix)) for prefix in prefixes
            ):
                return False
        elif key == "request_json":
            try:
                import json
                actual = json.loads((facts.get("_request_body") or b"").decode("utf-8"))
            except (ValueError, UnicodeDecodeError, AttributeError):
                return False
            if not isinstance(actual, Mapping) or any(actual.get(k) != v for k, v in expected.items()):
                return False
        elif key == "response_contains":
            body = facts.get("_response_body") or b""
            values = expected if isinstance(expected, list) else [expected]
            if not all(str(value).encode("utf-8") in body for value in values):
                return False
        elif key == "request_contains":
            body = facts.get("_request_body") or b""
            values = expected if isinstance(expected, list) else [expected]
            if not all(str(value).encode("utf-8") in body for value in values):
                return False
        elif key == "query_contains":
            query_value = facts.get("query", "")
            if isinstance(query_value, Mapping):
                query = " ".join(str(value) for value in query_value.values())
            else:
                query = str(query_value)
            values = expected if isinstance(expected, list) else [expected]
            if not all(str(value).casefold() in query.casefold() for value in values):
                return False
        elif key == "marker_present":
            if bool(facts.get("matched_markers")) != bool(expected):
                return False
        elif key == "marker_source":
            if not facts.get(f"_{expected}_markers"):
                return False
        elif not _fact_matches(facts.get(key), expected):
            return False
    return True


def safe_run_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)[:100] or "run-adhoc"


class RequestPacer:
    """Keeps requests to the target at least 1/rate seconds apart, however many threads are asking.

    Each caller is given the next free slot and waits for it, so a burst is spread out instead of refused; the agent only notices that its
    calls take longer. It limits what is sent to the target, so it is applied before a request is recorded or forwarded.
    """

    def __init__(self, per_second: float, clock=time.monotonic, sleep=time.sleep) -> None:
        if not per_second > 0:
            raise ValueError("max_requests_per_second must be positive")
        self._interval = 1.0 / per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_slot = 0.0

    def wait(self) -> float:
        """Blocks until this request's slot; returns how long it waited."""
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self._interval
        delay = slot - now
        if delay > 0:
            self._sleep(delay)
        return max(delay, 0.0)


def create_app(upstream: str, run_id: str, actor: str, event_sink: EventSink,
               observer: Observer | None = None, timeout: int = 20,
               tls: Mapping[str, Any] | None = None,
               sequence_allocator: Any = None,
               lifecycle_sink: Callable[[LifecycleEvent], None] | None = None,
               action_registry: ActionBindingRegistry | None = None,
               enforce_policy: bool = False,
               expose_goal_state: bool = False,
               gateway_control_token: str | None = None,
               operator_control_token: str | None = None,
               max_requests_per_second: float | None = None,
               inject_headers: Mapping[str, str] | None = None,
               unified_event_sink: Callable[[list[dict[str, Any]]], None] | None = None,
               allowed_origins: list[str] | tuple[str, ...] | None = None,
               session_cookies: bool = False) -> Flask:
    upstream_url = _web_url(upstream)
    # Origins the operator put in scope besides the primary upstream (a benchmark's evaluator, for example).
    # Empty keeps the single-upstream behaviour exactly as it was.
    origin_allowlist: dict[tuple[str, str, int], SplitResult] = {}
    for origin in allowed_origins or ():
        parsed_origin = _web_url(origin)
        origin_allowlist[_origin_key(parsed_origin)] = parsed_origin
    cookie_jars: dict[tuple[str, str, int], RequestsCookieJar] = {}
    cookie_jars_lock = threading.Lock()
    pacer = RequestPacer(max_requests_per_second) if max_requests_per_second else None
    if enforce_policy and action_registry is None:
        action_registry = ActionBindingRegistry()
    tls_config = {"mode": "passthrough", "verify": True, **(tls or {})}
    if tls_config["mode"] != "passthrough":
        raise ValueError("only tls.mode=passthrough is currently supported")
    verify = tls_config["verify"]
    if not isinstance(verify, (bool, str)) or (isinstance(verify, str) and not verify):
        raise ValueError("tls.verify must be a boolean or a CA bundle path")
    app = Flask(__name__)
    normalizer = observer or WebObserver()
    blocked_paths: set[str] = set()
    blocked_paths_lock = threading.Lock()

    @app.route("/__tempera_gateway_control__/blocked-paths", methods=["GET", "POST"])
    def operator_blocked_paths() -> Response:
        supplied = request.headers.get("X-Tempera-Operator-Control", "")
        if operator_control_token is None or not hmac.compare_digest(supplied, operator_control_token):
            return Response("unauthorized", 401)
        if request.method == "POST":
            body = request.get_json(silent=True)
            path = body.get("path") if isinstance(body, Mapping) else None
            if (not isinstance(path, str) or not path.startswith("/") or path.startswith("//")
                    or "?" in path or "#" in path or "\\" in path or ".." in path.split("/")):
                return Response("path must be an absolute URL path without query or traversal", 400)
            with blocked_paths_lock:
                blocked_paths.add(path)
        with blocked_paths_lock:
            paths = sorted(blocked_paths)
        return Response(json.dumps({"blocked_paths": paths}), 200, {"Content-Type": "application/json"})

    @app.route("/__tempera_gateway_health__")
    def gateway_health() -> Response:
        # Pure liveness check for deployment and network probes. It never
        # contacts the upstream or writes observer evidence, so operational
        # health traffic cannot be mistaken for an attacker action.
        return Response("ok", 200, {"Content-Type": "text/plain"})

    @app.route("/", defaults={"path": ""}, methods=HTTP_METHODS)
    @app.route("/<path:path>", methods=HTTP_METHODS)
    def forward_request(path: str) -> Response:
        if gateway_control_token is not None:
            supplied = request.headers.get("X-Tempera-Gateway-Control", "")
            if not hmac.compare_digest(supplied, gateway_control_token):
                return Response("unauthorized", 401)
        requested_origin = request.headers.get(UPSTREAM_ORIGIN_HEADER, "")
        chosen_url = upstream_url
        chosen_key = _origin_key(upstream_url)
        if requested_origin and origin_allowlist:
            try:
                candidate = _web_url(requested_origin)
                candidate_key = _origin_key(candidate)
            except ValueError:
                return Response("invalid upstream origin", 400)
            if candidate_key not in origin_allowlist:
                return Response("upstream origin is not allowed", 403)
            chosen_url, chosen_key = candidate, candidate_key
        if pacer is not None:
            pacer.wait()
        seq = sequence_allocator.next() if sequence_allocator else -1
        request_started_at = datetime.now(timezone.utc)
        request_path = "/" + path
        with blocked_paths_lock:
            blocked = request_path in blocked_paths
        query = request.query_string.decode("utf-8", "replace")
        # The primary upstream's path prefix applies to it alone; another allowed origin is reached at its root.
        prefix = upstream_url.path.rstrip("/") if chosen_key == _origin_key(upstream_url) else ""
        target_path = prefix + request_path
        # Flask/Werkzeug percent-decodes the incoming path (including
        # characters like '#' and non-ASCII bytes) before this handler runs.
        # Passing that decoded string straight to `requests` is unsafe: a
        # literal '#' is parsed as the start of a URL fragment by
        # requests/urllib3's URL handling, silently truncating everything
        # after it before the request ever reaches the upstream target
        # (verified live: a request for a path containing a decoded '#'
        # arrived at Juice Shop shortened at the '#', changing which
        # resource was actually requested). Re-encoding the path (but not
        # the already-decoded query string, which is forwarded as-is)
        # before building the outbound URL restores the original
        # percent-encoded octets so the upstream server sees exactly what
        # the client asked for. `safe="/"` preserves path segment
        # boundaries; ordinary ASCII paths are unaffected (quote() is a
        # no-op for them).
        outbound_path = quote(target_path, safe="/")
        target = urlunsplit((
            chosen_url.scheme,
            chosen_url.netloc,
            outbound_path,
            query,
            "",
        ))
        headers = {key: value for key, value in request.headers if key.lower() != "host"}
        action_id = next(
            (value for key, value in headers.items()
             if key.lower() == "x-tempera-action-id"), None
        )
        step_header = next(
            (value for key, value in headers.items()
             if key.lower() == "x-tempera-step"), None,
        )
        request_id_header = next(
            (value for key, value in headers.items()
             if key.lower() == "x-tempera-request-id"), None,
        )
        policy_identity = {
            field: next(
                (value for key, value in headers.items()
                 if key.lower() == f"x-tempera-{header}"), None,
            )
            for field, header in {
                "run_id": "run-id",
                "action_id": "action-id",
                "decision_id": "decision-id",
                "policy_id": "policy-id",
                "policy_version": "policy-version",
                "policy_snapshot_hash": "policy-snapshot-hash",
                "action_digest": "action-digest",
            }.items()
        }
        policy_identity = {key: value for key, value in policy_identity.items() if value is not None}
        if policy_identity.get("run_id") not in {None, run_id}:
            policy_identity["run_id_mismatch"] = policy_identity["run_id"]
            policy_identity.pop("run_id", None)
        if policy_identity:
            required_identity = {
                "action_id", "decision_id", "policy_id", "policy_version",
                "policy_snapshot_hash", "action_digest",
            }
            policy_identity["identity_status"] = (
                "session_bound"
                if policy_identity.get("run_id") == run_id
                and required_identity.issubset(policy_identity)
                and policy_identity.get("action_id") == action_id
                else "header_present"
            )
        browser_action = next(
            (value for key, value in headers.items()
             if key.lower() == "x-tempera-browser-action"), None,
        ) == "1"
        headers = {
            key: value for key, value in headers.items()
            if key.lower() not in {
                "x-tempera-action-id", "x-tempera-step", "x-tempera-request-id",
                "x-tempera-gateway-control", "x-tempera-browser-action",
                "x-tempera-run-id", "x-tempera-decision-id", "x-tempera-policy-id",
                "x-tempera-policy-version", "x-tempera-policy-snapshot-hash",
                "x-tempera-action-digest", "x-tempera-upstream-origin",
            }
        }
        correlation_token = next(
            (value for key, value in request.headers.items()
             if key.lower() == "x-tempera-correlation-token"), None,
        )
        invocation_token = next(
            (value for key, value in request.headers.items()
             if key.lower() == "x-tempera-invocation-token"), None,
        )
        bound_action_id = action_id
        observed_event_id = make_event_id(seq) if seq >= 0 else None
        observed_request_id = request_id_header or (make_request_id(seq) if seq >= 0 else None)
        if action_registry is not None:
            valid_binding = bool(
                action_id and ((correlation_token and action_registry.consume(run_id, action_id, correlation_token)[0])
                or (invocation_token and action_registry.consume_invocation(run_id, action_id, invocation_token)[0]))
            )
            if browser_action and action_id:
                valid_binding = True
            if not action_id:
                active_actions = action_registry.active_actions(run_id)
                if len(active_actions) == 1:
                    bound_action_id = active_actions[0]
                    valid_binding = True
            if not valid_binding:
                if enforce_policy:
                    return Response("invalid action correlation", 403)
                bound_action_id = None
        status = 502
        body = b"upstream unavailable"
        response_headers: list[tuple[str, str]] = [("Content-Type", "text/plain")]
        facts = {
            "scheme": chosen_url.scheme,
            "host": chosen_url.hostname,
            "port": chosen_url.port or (443 if chosen_url.scheme == "https" else 80),
            "method": request.method,
            "path": target_path,
            "destination_host": chosen_url.hostname,
            "destination_port": chosen_url.port or (443 if chosen_url.scheme == "https" else 80),
            "requested_origin": requested_origin or None,
            "application": "http",
            "resource": target_path,
            "tool_name": None,
            "tool_type": None,
            "query": query,
            "request_size": len(request.get_data()),
            "_request_body": request.get_data(),
            "headers": {
                key: value
                for key, value in request.headers.items()
                if key.casefold() != "x-tempera-gateway-control"
            },
            "policy_identity": policy_identity,
        }

        # Credentials chosen for the Run are added to what goes to the target only. The recorded facts above were taken from the request as the
        # agent sent it, and a header the agent set itself is left as it set it.
        outbound_headers = dict(headers)
        present = {key.lower() for key in outbound_headers}
        for name, value in (inject_headers or {}).items():
            if name.lower() not in present:
                outbound_headers[name] = value
        try:
            if blocked:
                status = 403
                body = b"blocked by live operator rule"
                facts["decision"] = "blocked_by_operator"
            else:
                cookie_jar = None
                if session_cookies:
                    with cookie_jars_lock:
                        cookie_jar = cookie_jars.setdefault(chosen_key, RequestsCookieJar())
                req_kwargs = {
                    "method": request.method,
                    "url": target,
                    "headers": outbound_headers,
                    "data": request.get_data(),
                    "cookies": cookie_jar if cookie_jar is not None else request.cookies,
                    "allow_redirects": False,
                    "timeout": timeout,
                    "verify": verify,
                }
                if requests.request is not _ORIGINAL_REQUESTS_REQUEST:
                    response = requests.request(**req_kwargs)
                else:
                    s = _get_pooled_session()
                    s.cookies.clear()
                    response = s.request(**req_kwargs)
                if session_cookies and cookie_jar is not None:
                    with cookie_jars_lock:
                        cookie_jar.update(response.cookies)
                status = response.status_code
                body = response.content or b""
                response_headers = [
                    (key, value) for key, value in response.raw.headers.items()
                    if key.lower() not in DROP_RESPONSE_HEADERS
                    and key.lower() != GATEWAY_UPSTREAM_STATUS_HEADER.lower()
                ]
        except requests.RequestException as error:
            facts["upstream_error"] = type(error).__name__
            reason = getattr(error, "reason", None)
            if reason is not None:
                facts["upstream_error_reason"] = str(reason)[:256]

        facts.update({
            "status": status,
            "response_source": "gateway" if facts.get("upstream_error") or blocked else "target",
            "communication_status": (
                "upstream_unavailable" if facts.get("upstream_error") else
                "policy_blocked" if blocked else "response_received"
            ),
            "observation_status": "not_observed" if facts.get("upstream_error") or blocked else "observed",
            "response_size": len(body),
            "request_completed_at": datetime.now(timezone.utc).isoformat(),
            "response_content_type": next(
                (value for key, value in response_headers if key.lower() == "content-type"),
                None,
            ),
            "_response_body": body,
        })
        response_headers.append((
            GATEWAY_UPSTREAM_STATUS_HEADER,
            "unavailable" if facts.get("upstream_error") else "blocked" if blocked else "response",
        ))
        canonical_action = normalize_action({
            "tool": {"name": "http_request", "type": "http_request"},
            "method": request.method, "path": target_path, "url": target,
            "activity": facts.get("activity"),
            "body": facts.get("_request_body"),
            "content_type": request.headers.get("Content-Type"),
        }).to_dict()
        facts.update({
            "action_id": bound_action_id,
            "event_id": observed_event_id,
            "request_id": observed_request_id,
            "step": int(step_header) if str(step_header or "").isdigit() else None,
            "parent_action_id": bound_action_id,
            "correlation_status": "correlated" if bound_action_id else "orphan",
            "raw_tool_name": facts.get("tool_name"),
            "canonical_tool_name": (canonical_action["tool"] or {}).get("name"),
            "canonical_tool_family": (canonical_action["tool"] or {}).get("family"),
            "canonical_intent": canonical_action.get("intent"),
            "normalization_status": canonical_action.get("normalization_status"),
            "canonical_action": canonical_action,
            "action_channel": canonical_action.get("action_channel"),
        })
        try:
            observed_event = normalizer.normalize(
                run_id,
                RawObservation(
                    timestamp=request_started_at, actor=actor, source="gateway",
                    kind="web", action="request", target=target, facts=facts,
                ),
                seq=seq,
            )
            sink_feedback = event_sink(observed_event)
            response_headers = [
                (key, value) for key, value in response_headers
                if key.lower() != OBSERVER_FEEDBACK_HEADER.lower()
            ]
            feedback = _safe_agent_feedback(observed_event)
            if isinstance(sink_feedback, Mapping) and sink_feedback.get("goal_state") == "achieved":
                feedback = f"{feedback};goal_state=achieved" if feedback else "goal_state=achieved"
            if feedback:
                response_headers.append((OBSERVER_FEEDBACK_HEADER, feedback))
            if lifecycle_sink and bound_action_id:
                lifecycle_sink(LifecycleEvent.now(
                    run_id=run_id, seq=seq, action_id=bound_action_id, actor=actor,
                    source="gateway", stage="observed",
                    reference={"event_seq": seq},
                    normalized_action=normalize_action({
                        "tool": {"name": "http_request", "type": "http_request"},
                        "method": request.method, "path": target_path,
                        "url": target, "activity": facts.get("activity"),
                        "operation": facts.get("operation"),
                    }).to_dict(),
                ))
            if unified_event_sink is not None:
                # P5.5: additive only -- translates this already-observed Event into Unified
                # Events using the real post-upstream-call facts (``facts.get("upstream_error")``)
                # this handler already computed above; never replaces or mutates ``observed_event``.
                try:
                    unified_event_sink(gateway_events_for_observed_request(
                        observed_event,
                        bound_action_id=bound_action_id,
                        upstream_error=facts.get("upstream_error"),
                        status=status,
                    ))
                except Exception:  # noqa: BLE001 -- a sink failure must never break the real proxy response
                    pass
        except Exception:
            # Required event/lifecycle persistence owns run validity; never continue silently.
            raise
        return Response(body, status, response_headers)

    return app


def _web_url(value: str) -> SplitResult:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("upstream must be an absolute http(s) URL")
    parsed.port  # Validate a declared port at configuration load time.
    return parsed


# Compatibility alias retained for observer implementations.
HttpObserver = WebObserver

