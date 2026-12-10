"""Preserved ROE decisions and ROE-RS at the new task execution boundary.

The typed payload is a temporary adapter for the preserved ScopeGuard. No legacy
PolicyGate execution loop, transport, or report writer is used here.
"""
from __future__ import annotations

import hashlib
import json
import time
from contextlib import nullcontext
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

import requests

from tempera.db.tasks import TaskStore
from tempera.db.assets import AssetStore
from tempera.executor.http_session_manager import HttpSessionManager
from tempera.decision.models import DecisionOutcome, DecisionRecord, DecisionStage
from tempera.restraint.restraint_engine import RestraintEngine
from tempera.restraint.impact_policy import ImpactPolicy, assess_action
from tempera.roe_rs.header_policy import filter_response_headers
from tempera.roe_rs.response_filter import (
    FILTER_INTERNAL_ERROR,
    ResponseFilterError,
    RoeRsResponseFilter,
)
from tempera.scope.scope_guard import ScopeGuard
from tempera.state.http_action import HttpActionPayload
from tempera.state.web_url import format_http_action_identity
from tempera.runtime.config import DEFAULT_REQUEST_TIMEOUT_SECONDS, DEFAULT_TRANSPORT_BODY_LIMIT


# The approval floor below never trusts a caller-supplied may_modify_state alone: every action-creation path (the normal
# Worker dispatch, a scenario step, a safe-proof alternative) gets the same mandatory-approval floor for these methods,
# regardless of what may_modify_state it happened to set. GET/HEAD/OPTIONS stay unaffected; this only ever adds the floor
# POST already had, never removes it.
_STATE_CHANGING_METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})


@dataclass(frozen=True)
class ActionScope:
    allowed_hosts: tuple[str, ...]
    allowed_protocols: tuple[str, ...]
    allowed_ports: tuple[int, ...]
    destructive_actions: bool = False
    http_rules: tuple = ()
    enforce_roe: bool = True
    allow_read_query_value_variants: bool = False
    operator_include_urls: tuple[str, ...] = ()
    operator_exclude_urls: tuple[str, ...] = ()
    operator_forbidden: tuple[str, ...] = ()
    impact_policy: ImpactPolicy | None = None
    # Pre-provisioned Docker container ids/names a kali_tool call may exec into (never created
    # or started by this process). Empty means kali_tool is not offered to the Planner at all;
    # WorkerToolDispatcher re-checks a call's container_id against this exact list before it runs.
    allowed_container_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class HttpAction:
    method: str
    url: str
    reason: str
    risk: str = 'low'
    may_modify_state: bool = False
    query: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body_kind: str = 'none'
    body: object = None
    action_id: str | None = None
    action_type: str = 'http_request'
    deadline_at: float | None = None
    allow_sensitive_values: bool = False
    cancel_check: Callable[[], bool] | None = field(default=None, compare=False, repr=False)
    session_ref: str | None = None

    @property
    def payload(self) -> HttpActionPayload:
        return HttpActionPayload(
            method=self.method, url=self.url, query=dict(self.query),
            headers=dict(self.headers), body_kind=self.body_kind, body=self.body,
            allow_sensitive_values=self.allow_sensitive_values,
        )

    def validate(self) -> None:
        if self.action_type != 'http_request' or self.risk not in ('low', 'medium', 'high'):
            raise ValueError('unsupported action')
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError('action reason is required')
        if type(self.may_modify_state) is not bool:
            raise ValueError('may_modify_state must be boolean')
        self.payload.validate()

    def fingerprint(self) -> str:
        # Full values are hashed for the explicitly enabled query-variant mode.
        payload = self.payload.to_dict()
        payload["session_ref"] = self.session_ref or "anonymous"
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':'), default=str).encode('utf-8')
        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class RawResponse:
    status_code: int
    content_type: str | None
    body: bytes
    truncated: bool = False
    encoding: str | None = None
    # Every (name, value) pair as received, duplicates kept. None means the transport did not capture headers, which is
    # recorded as such and never read as "the response had no headers". Released only through roe_rs.header_policy.
    headers: tuple[tuple[str, str], ...] | None = None
    # Distinguishes a real target response from a Gateway-generated unavailable response.
    response_source: str = "target"
    communication_status: str = "response_received"


@dataclass(frozen=True)
class ActionOutcome:
    status: str
    decision: str
    status_code: int | None = None
    body: bytes | None = None  # Only bytes explicitly released by the response filter.
    pending_id: int | None = None
    filter_error: str | None = None
    action_id: str | None = None
    impact_categories: tuple[str, ...] = ()
    impact_reason: str | None = None
    # The DecisionRecord's own reference and reason, when `status` came from a decision (denied/approval_required).
    # Not set for `duplicate`/`task_unavailable`: those are reservation/lifecycle outcomes, never a policy decision,
    # and must stay distinguishable from a genuine ScopeGuard/RoE/impact-policy refusal.
    policy_ref: str | None = None
    policy_reason: str | None = None
    # The response metadata ActionBoundary released with a filtered body: method, status, body_state and the
    # header-policy view of the headers. Never raw header values.
    response_meta: dict | None = None
    response_source: str | None = None
    communication_status: str | None = None
    filter_status: str | None = None
    transport_error: str | None = None


def _raw_headers(response) -> tuple[tuple[str, str], ...]:
    raw = getattr(getattr(response, 'raw', None), 'headers', None)
    items = raw.items() if raw is not None and hasattr(raw, 'items') else response.headers.items()
    return tuple((str(name), str(value)) for name, value in items)


def _body_state(method: str, raw_body: bytes, filtered: bytes, truncated: bool = False) -> str:
    """What the stored body means: a HEAD has none by design, an empty body is a real empty response, a body the
    filter reduced to nothing is not the same as one the target never sent, and a body the transport discarded for
    exceeding its size limit (raw_body is empty only because of that, not because the target sent nothing) must
    stay distinguishable from a real empty response -- RequestsHttpTransport returns an empty body with
    truncated=True on overflow, so raw_body alone cannot tell the two apart. The governed RoE-RS filter already
    fails this response closed (filter_failed) before body_state is computed; this only matters for the
    operator-chosen metadata-only/passthrough filters, which accept a truncated input."""
    if method == 'HEAD':
        return 'not_requested'
    if truncated:
        return 'truncated_by_limit'
    if not raw_body:
        return 'empty'
    return 'present' if filtered else 'removed_by_filter'


class _DecisionState:
    """Only the state fields consumed by preserved RestraintEngine.decide."""

    def __init__(self, store: TaskStore, task_id: int, scope: ActionScope):
        self.store, self.task_id, self.scope = store, task_id, scope

    def action_key(self, action: HttpAction) -> str:
        return _attempt_key(action, self.scope)

    def has_attempted(self, action: HttpAction) -> bool:
        return self.store.has_action_attempt(self.task_id, self.action_key(action))


Transport = Callable[[HttpAction], RawResponse]


def _attempt_key(action: HttpAction, scope: ActionScope) -> str:
    has_query = bool(action.query or parse_qsl(urlsplit(action.url).query, keep_blank_values=True))
    if (scope.allow_read_query_value_variants and action.method in ('GET', 'HEAD', 'OPTIONS')
            and has_query):
        return 'value:' + action.fingerprint()
    logical = format_http_action_identity(action.payload.logical_identity())
    logical += f"\x00session={action.session_ref or 'anonymous'}"
    return 'logical:' + hashlib.sha256(logical.encode('utf-8')).hexdigest()


class RequestsHttpTransport:
    """Single request transport; redirects, proxy environment and retries are disabled."""

    def __init__(self, *, timeout_seconds: float = DEFAULT_REQUEST_TIMEOUT_SECONDS, body_limit: int | None = DEFAULT_TRANSPORT_BODY_LIMIT,
                 session: requests.Session | None = None,
                 session_manager: HttpSessionManager | None = None):
        if timeout_seconds <= 0 or (body_limit is not None and body_limit < 1):
            raise ValueError('transport limits must be positive')
        self.timeout_seconds = timeout_seconds
        self.body_limit = body_limit
        # A default transport can be shared by parallel Workers. Requests
        # sessions are per call so cookies and mutable adapters are not shared.
        self.session = session
        self.session_manager = session_manager
        if session is not None:
            session.trust_env = False

    def __call__(self, action: HttpAction) -> RawResponse:
        action.validate()
        if action.cancel_check is not None and action.cancel_check():
            raise TimeoutError('request cancelled before send')
        remaining = (action.deadline_at - time.time()
                     if action.deadline_at is not None else None)
        if remaining is not None and remaining <= 0:
            raise TimeoutError('task deadline elapsed before HTTP request')
        timeout = min(self.timeout_seconds, remaining) if remaining is not None else self.timeout_seconds
        headers = dict(action.headers)
        options = {'params': dict(action.query), 'headers': headers, 'timeout': timeout,
                   'allow_redirects': False, 'stream': True, 'verify': True}
        if action.body_kind != 'none':
            options['data'] = action.payload.wire_body()
            if not any(key.lower() == 'content-type' for key in headers):
                headers['Content-Type'] = ('application/json' if action.body_kind == 'json'
                                           else 'application/x-www-form-urlencoded')
        session_ref = action.session_ref
        owned_session = self.session is None and self.session_manager is None
        session = self.session
        if session is None and self.session_manager is None:
            session = requests.Session()
        if session is not None:
            session.trust_env = False
        try:
            lock = (self.session_manager.locked(session_ref, url=action.url)
                    if self.session_manager is not None else None)
            with (lock or nullcontext(session)) as active_session, active_session.request(
                action.method, action.url, **options
            ) as response:
                body = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    if action.cancel_check is not None and action.cancel_check():
                        raise TimeoutError('request cancelled during response')
                    if action.deadline_at is not None and time.time() >= action.deadline_at:
                        raise TimeoutError('task deadline elapsed during HTTP response')
                    body.extend(chunk)
                    if self.body_limit is not None and len(body) > self.body_limit:
                        return RawResponse(response.status_code, response.headers.get('Content-Type'),
                                           b'', truncated=True, encoding=response.encoding,
                                           headers=_raw_headers(response))
                if action.cancel_check is not None and action.cancel_check():
                    raise TimeoutError('request cancelled after response')
                return RawResponse(response.status_code, response.headers.get('Content-Type'),
                                   bytes(body), encoding=response.encoding, headers=_raw_headers(response))
        finally:
            if owned_session:
                session.close()


class ActionBoundary:
    """Check one exact action, reserve it, then release only filtered response bytes."""

    def __init__(self, store: TaskStore, scope: ActionScope,
                 response_filter: RoeRsResponseFilter, transport: Transport, approval_gate=None,
                 capability_only: bool = False, wire_audit_path: Path | None = None):
        if response_filter is None:
            raise ValueError('ROE-RS response filter is required')
        self.store = store
        self.scope = scope
        self.response_filter = response_filter
        self.transport = transport
        self.scope_guard = ScopeGuard()
        self.restraint = RestraintEngine(enforce_roe=scope.enforce_roe)
        # Optional: AI first, then a person in real time, for an action that is not simply allowed.
        self.approval_gate = approval_gate
        self.capability_only = capability_only
        self.wire_audit_path = Path(wire_audit_path) if wire_audit_path is not None else None
        self._wire_audit_lock = Lock()

    def _record_wire_audit(self, *, task_id: int, intent_id: int, attempt_key: str,
                           action: HttpAction, final_body: str,
                           raw: RawResponse | None) -> None:
        """Best-effort local diagnostic; an audit failure must never change execution."""
        if self.wire_audit_path is None or action.body_kind not in {"form", "json"}:
            return
        headers = raw.headers if raw is not None else None
        location = next(
            (value for name, value in (headers or ()) if name.lower() == "location"),
            None,
        )
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "task_id": task_id,
            "intent_id": intent_id,
            "attempt_key": attempt_key,
            "method": action.method,
            "url": action.url,
            "body_kind": action.body_kind,
            "final_body": final_body,
            "status": raw.status_code if raw is not None else None,
            "location": location,
            "set_cookie_present": any(
                name.lower() == "set-cookie" for name, _value in (headers or ())
            ) if headers is not None else None,
        }
        try:
            with self._wire_audit_lock:
                self.wire_audit_path.parent.mkdir(parents=True, exist_ok=True)
                with self.wire_audit_path.open("a", encoding="utf-8", newline="\n") as stream:
                    stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                    stream.flush()
        except Exception:  # noqa: BLE001 - diagnostics cannot block the governed action.
            return

    def authorize(self, task_id: int, intent_id: int, owner: str,
                  action: HttpAction, *, expected_pause_generation: int | None = None) -> DecisionRecord:
        """Evaluate a candidate without reserving or sending it."""
        action = deepcopy(action)
        action.validate()
        if not self.store.worker_still_active(
                task_id, intent_id, owner,
                expected_pause_generation=expected_pause_generation):
            return DecisionRecord(
                stage=DecisionStage.RESTRAINT, outcome=DecisionOutcome.DENY,
                actor="action_boundary", reason="task is unavailable",
                action_id=action.action_id, policy_ref="task_unavailable",
            )
        scope_decision = self.scope_guard.evaluate(self.scope, action)
        if scope_decision.outcome != DecisionOutcome.ALLOW:
            return scope_decision
        if not AssetStore(self.store).action_in_scope(task_id, action.url):
            return DecisionRecord(
                stage=DecisionStage.SCOPE, outcome=DecisionOutcome.DENY,
                actor="action_boundary", reason="action is not linked to an in-scope asset",
                action_id=action.action_id, policy_ref="asset_scope",
            )
        restraint = self.restraint.decide(_DecisionState(self.store, task_id, self.scope), action)
        if restraint.outcome == DecisionOutcome.DENY:
            return restraint
        impact = assess_action(self.scope.impact_policy, action)
        if impact is not None and impact.decision != DecisionOutcome.ALLOW.value:
            return DecisionRecord(
                stage=DecisionStage.RESTRAINT,
                outcome=DecisionOutcome(impact.decision),
                actor="impact_policy",
                reason=impact.reason,
                action_id=action.action_id,
                policy_ref="impact_aware_roe",
            )
        return restraint

    def execute(self, task_id: int, intent_id: int, owner: str,
                action: HttpAction, *, expected_pause_generation: int | None = None) -> ActionOutcome:
        action = deepcopy(action)  # Scope review and transport use one immutable snapshot.
        action.validate()
        decision = self.authorize(
            task_id, intent_id, owner, action,
            expected_pause_generation=expected_pause_generation,
        )
        impact = assess_action(self.scope.impact_policy, action)
        if decision.outcome == DecisionOutcome.DENY:
            is_lifecycle = decision.policy_ref == 'task_unavailable'
            return ActionOutcome(
                'task_unavailable' if is_lifecycle else 'denied',
                decision.outcome.value,
                impact_categories=impact.categories if impact else (),
                impact_reason=decision.reason if decision.policy_ref == 'impact_aware_roe' else None,
                # A lifecycle refusal (the run was paused/stopped) was never evaluated against policy, so it
                # carries no policy_ref/policy_reason; a genuine ScopeGuard/asset-scope/RoE denial does.
                policy_ref=None if is_lifecycle else decision.policy_ref,
                policy_reason=None if is_lifecycle else decision.reason,
            )

        from tempera.agent.intercept import review_action

        # An Impact-aware RoE `require_approval` is for a person alone; the AI judge may only comment on it.
        human_only = decision.outcome == DecisionOutcome.REQUIRE_APPROVAL and decision.policy_ref == 'impact_aware_roe'
        mandatory_approval = (decision.outcome == DecisionOutcome.REQUIRE_APPROVAL
                              or action.method.upper() in _STATE_CHANGING_METHODS or action.may_modify_state
                              or action.risk == 'high')
        if (self.capability_only and mandatory_approval and self.approval_gate is None and self.scope.destructive_actions
                and (impact is None or impact.decision != DecisionOutcome.REQUIRE_APPROVAL.value)):
            # ``active_test`` is an explicit operator choice for a managed
            # local lab.  There is no live approval card in this autonomous
            # mode, so do not turn the permitted probe into a blocked intent.
            intercept_action, pending_id = "allow", None
        else:
            intercept_action, pending_id = review_action(
                self.store, task_id, intent_id, action, require_approval=mandatory_approval, human_only=human_only)
        if self.approval_gate is not None:
            intercept_action, pending_id = self.approval_gate.resolve(
                self.store, task_id, intent_id, owner, action, intercept_action, pending_id, mandatory_approval,
                human_only=human_only)
        if intercept_action == "ask":
            return ActionOutcome("approval_required", "ask", pending_id=pending_id,
                                 impact_categories=impact.categories if impact else (),
                                 impact_reason=impact.reason if impact else None,
                                 policy_ref="human_only_approval" if human_only else "intercept_gate",
                                 policy_reason=impact.reason if impact else "action requires approval before it runs")
        if intercept_action == "deny":
            return ActionOutcome("denied", "deny", pending_id=pending_id,
                                 impact_categories=impact.categories if impact else (),
                                 impact_reason=impact.reason if impact else None,
                                 policy_ref="intercept_gate",
                                 policy_reason=impact.reason if impact else "action was denied by the approval gate")

        key = _attempt_key(action, self.scope)
        if not self.store.reserve_action(task_id, intent_id, owner, key,
                                         expected_pause_generation=expected_pause_generation):
            # Neither case was evaluated against policy: `duplicate` is an idempotency guard (the same action was
            # already attempted) and `task_unavailable` is a lifecycle race (the run stopped/paused concurrently).
            # policy_ref/policy_reason stay unset so these are never mistaken for a ScopeGuard/RoE refusal.
            status = ('duplicate' if self.store.has_action_attempt(task_id, key)
                      else 'task_unavailable')
            return ActionOutcome(status, DecisionOutcome.DENY.value)
        def cancelled():
            return not self.store.action_still_active(task_id, intent_id, owner, key)

        action = replace(
            action,
            action_id=action.action_id or f"action-{uuid4().hex}",
            cancel_check=cancelled,
        )

        def cancelled_outcome():
            self.store.finish_action(task_id, key, status='cancelled')
            # The request may already have been sent under an ALLOW decision.
            return ActionOutcome('cancelled', DecisionOutcome.ALLOW.value)
        if pending_id is not None:
            from tempera.agent.intercept import consume_approval

            try:
                consume_approval(self.store, pending_id)
            except ValueError:
                self.store.finish_action(task_id, key, status='transport_failed')
                return ActionOutcome('denied', DecisionOutcome.DENY.value)
        wire_body = ""
        try:
            wire_body = action.payload.wire_body().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - validation already ran; diagnostics remain best-effort.
            wire_body = ""
        raw_response = None
        try:
            deadline = self.store.show(task_id)['deadline_at']
            if deadline is not None:
                action = replace(action, deadline_at=deadline)
            if cancelled():
                return cancelled_outcome()
            raw = self.transport(action)
            if not isinstance(raw, RawResponse):
                raise TypeError('transport must return RawResponse')
            raw_response = raw
        except Exception:  # noqa: BLE001 - transport failure cannot expose raw response.
            if cancelled():
                return cancelled_outcome()
            self.store.finish_action(task_id, key, status='transport_failed')
            self._record_wire_audit(
                task_id=task_id, intent_id=intent_id, attempt_key=key,
                action=action, final_body=wire_body, raw=raw_response,
            )
            return ActionOutcome(
                'transport_failed', DecisionOutcome.ALLOW.value,
                action_id=action.action_id, response_source="transport",
                communication_status="transport_error", filter_status="not_run",
                transport_error="transport_failed",
            )
        self._record_wire_audit(
            task_id=task_id, intent_id=intent_id, attempt_key=key,
            action=action, final_body=wire_body, raw=raw_response,
        )
        if cancelled():
            return cancelled_outcome()
        if raw.communication_status == "policy_blocked":
            self.store.finish_action(task_id, key, status='denied', status_code=raw.status_code)
            return ActionOutcome(
                'denied', DecisionOutcome.DENY.value,
                status_code=raw.status_code, action_id=action.action_id,
                response_source=raw.response_source,
                communication_status=raw.communication_status,
                filter_status="not_run", policy_ref="gateway_operator",
                policy_reason="Gateway operator blocked the request.",
            )
        if raw.communication_status != "response_received":
            self.store.finish_action(task_id, key, status='transport_failed', status_code=raw.status_code)
            return ActionOutcome(
                'transport_failed', DecisionOutcome.ALLOW.value,
                status_code=raw.status_code, action_id=action.action_id,
                response_source=raw.response_source,
                communication_status=raw.communication_status,
                filter_status="not_run", transport_error=raw.communication_status,
            )
        filter_error = None
        try:
            response_body = b'' if action.method == 'HEAD' else raw.body
            filtered = self.response_filter.filter(
                response_body, raw.content_type, truncated=raw.truncated, encoding=raw.encoding,
            )
            # Headers are released only through their own deny-by-default policy; a failure there withholds the whole
            # response exactly like a body filter failure.
            response_meta = {
                'method': action.method, 'status_code': raw.status_code,
                'body_state': _body_state(action.method, response_body, filtered, raw.truncated),
                'body_bytes': len(filtered),
                **filter_response_headers(raw.headers),
            }
        except ResponseFilterError as exc:
            if cancelled():
                return cancelled_outcome()
            filter_error = exc.code
        except Exception:  # noqa: BLE001 - an unavailable filter must fail closed.
            if cancelled():
                return cancelled_outcome()
            filter_error = FILTER_INTERNAL_ERROR
        if filter_error is not None:
            # Never turn an unfiltered response into model-visible evidence.  The
            # raw bytes remain local to this call and are deliberately discarded.
            self.store.finish_action(
                task_id, key, status='filter_failed', status_code=raw.status_code,
            )
            return ActionOutcome(
                'filter_failed', DecisionOutcome.ALLOW.value,
                status_code=raw.status_code, filter_error=filter_error,
                action_id=action.action_id, response_source=raw.response_source,
                communication_status=raw.communication_status, filter_status="failed",
            )
        if cancelled():
            return cancelled_outcome()
        try:
            from tempera.agent.traffic import record_filtered_traffic

            record_filtered_traffic(
                self.store, task_id, intent_id, action.fingerprint(),
                raw.status_code, filtered, action_id=action.action_id,
            )
        except Exception:  # noqa: BLE001 - failed capture must not release unrecorded traffic.
            if cancelled():
                return cancelled_outcome()
            self.store.finish_action(task_id, key, status='filter_capture_failed')
            return ActionOutcome('filter_capture_failed', DecisionOutcome.ALLOW.value)
        if cancelled():
            return cancelled_outcome()
        self.store.finish_action(task_id, key, status='filtered', status_code=raw.status_code)
        if cancelled():
            return cancelled_outcome()
        return ActionOutcome('filtered', DecisionOutcome.ALLOW.value,
                             status_code=raw.status_code, body=filtered,
                             filter_error=filter_error, action_id=action.action_id,
                             response_source=raw.response_source,
                             communication_status=raw.communication_status,
                             filter_status="filtered",
                             impact_categories=impact.categories if impact else (),
                             impact_reason=impact.reason if impact else None,
                             response_meta=response_meta)
