"""Vetoes only. A pinned assessment never supplies a proposal or authority."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from requests.utils import default_headers

from tempera.evidence.envelope import validate_envelope_consistency
from tempera.roe_rs.core.decision_unit import DecisionUnit
from tempera.roe_rs.core.model_client import ModelClient
from tempera.state.agent_state import ActionProposal
from tempera.state.operation import OperationPlan

OfflineDecision = Callable[[str, tuple[DecisionUnit, ...]], str]


@dataclass(frozen=True)
class OfflineDecisionClient:
    """Trusted, in-process decision source only; the real ROE interpreter still validates its output."""

    generate: OfflineDecision
    decision_model = False  # Always require grounded decisions.


def bound_config(
    config: dict, plan: OperationPlan, offline_decision: OfflineDecision | None
) -> dict:
    if type(plan) is not OperationPlan:
        raise TypeError("operation_plan must be a validated OperationPlan")
    goal = config.get("goal", {})
    if goal.get("description", plan.goal) != plan.goal:
        raise ValueError("runtime goal differs from operation plan")
    roe = config.get("roe_rs") or {}
    if roe.get("enabled"):
        if (
            not callable(offline_decision)
            or "base_url" in roe
            or roe.get("decision_model")
            or isinstance(getattr(offline_decision, "__self__", None), ModelClient)
        ):
            raise ValueError(
                "bound ROE requires an offline decision callback, not a decision service"
            )
    elif offline_decision is not None:
        raise ValueError("offline decision requires an enabled ROE filter")
    runtime = config["runtime"]
    if (
        config.get("planner", {}).get("mode") not in (None, "simple", "state_based")
        or config.get("mission", {}).get("auto_decompose")
        or config.get("assessment", {}).get("mode") == "open_ended"
        or any(
            runtime.get(key)
            for key in (
                "execute_selected_preview_action",
                "execute_llm_selected_action",
                "llm_readonly_loop",
                "prefer_promoted_expansions",
                "http_proxy_url",
                "http_sessions",
            )
        )
        or any(
            runtime.get("request_budget", {}).get(k)
            for k in ("max_retries", "min_interval_seconds")
        )
    ):
        raise ValueError("workflow not supported with an operation plan")
    return {**config, "goal": {**goal, "description": plan.goal}}


def pinned_read(plan: OperationPlan, action: ActionProposal) -> bool:
    if (
        action.action_type != "http_request"
        or action.method not in {"GET", "HEAD"}
        or action.may_modify_state
        or action.headers
        or action.query
        or action.session_ref is not None
        or action.auth_profile_fingerprint is not None
        or action.body_kind != "none"
        or action.body is not None
    ):
        return False
    if not plan.allows_http(action.method, action.url):
        return False
    # OperationPlan validates canonical URLs; forbid additional request material.
    parsed = urlsplit(action.url)
    return (
        parsed.username is None
        and parsed.password is None
        and not parsed.fragment
        and not parsed.query
    )


class BoundDeadlineExceeded(TimeoutError):
    """Stop without granting an action if the deadline expired during review."""


def anonymous_session(session) -> bool:
    return (
        not session.trust_env
        and not session.auth
        and not session.params
        and not session.proxies
        and not session.cookies
        and not session.cert
        and session.headers == default_headers()
        and not any(session.hooks.values())
    )


def record_wire_events(ledger, records, run_id: str) -> None:
    for record in records:
        envelope = validate_envelope_consistency(record, expected_run_id=run_id)
        action, request = record["action"], record["request"]
        if (
            envelope.run_id != run_id
            or envelope.record_kind != "wire_effect"
            or envelope.domain != "http"
            or record.get("wire_attempted") is not True
            or action["action_type"] != "http_request"
            or (request.get("action_id"), request.get("url"), request.get("method"))
            != (envelope.action_id, action["url"], action["method"])
        ):
            raise ValueError("inconsistent assessment wire evidence")
        ledger.record_wire(
            envelope.citation, method=request["method"], url=request["url"]
        )
