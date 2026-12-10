"""Make the Agent's requests identifiable to the independent Gateway.

The Gateway records every request it forwards and correlates it by the ``X-Tempera-Action-Id`` header; it also requires its
control token in ``X-Tempera-Gateway-Control``. Both headers are added here, one layer below the action boundary: the action's own
header allowlist (``HttpActionPayload``) is deliberately closed to the planner and stays untouched, and these headers are
infrastructure, not something the planner can set or see.

The token is read from the environment variable named in the config at call time. It lives only in the per-call session object
and is never stored, logged or written to a report. A missing token fails the request closed: nothing is sent.

Adding these headers does not make Agent evidence independent. Independence comes only from the Gateway's own sealed export.
"""
from __future__ import annotations

import os
from http.cookiejar import DefaultCookiePolicy
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from tempera.agent.action_boundary import HttpAction, RawResponse, RequestsHttpTransport

ACTION_ID_HEADER = "X-Tempera-Action-Id"
CONTROL_HEADER = "X-Tempera-Gateway-Control"
_DEFAULT_TOKEN_ENV = "TEMPERA_GATEWAY_CONTROL_TOKEN"
GATEWAY_UPSTREAM_STATUS_HEADER = "X-Tempera-Gateway-Upstream-Status"
# The Gateway rewrites the URL to its own origin, so the real destination (scheme://host:port) travels here.
# It is validated against the run's operator-approved origins before anything is forwarded.
UPSTREAM_ORIGIN_HEADER = "X-Tempera-Upstream-Origin"


class GatewaySession(requests.Session):
    """A one-request session that adds the Gateway identification headers when the request is prepared."""

    def __init__(self, identification: dict[str, str]) -> None:
        super().__init__()
        self._identification = dict(identification)
        self.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))  # no cookies, as with the default per-call session

    def prepare_request(self, request: requests.Request) -> requests.PreparedRequest:
        prepared = super().prepare_request(request)
        prepared.headers.update(self._identification)
        return prepared

    def __repr__(self) -> str:  # the headers hold the token
        return "GatewaySession()"


class GatewayTransport:
    """Sends each action through a fresh GatewaySession using the wrapped transport's own limits."""

    def __init__(self, inner: RequestsHttpTransport, *, gateway_url: str | None = None,
                 control_token_env: str = _DEFAULT_TOKEN_ENV) -> None:
        if not isinstance(inner, RequestsHttpTransport) or inner.session is not None:
            raise TypeError("gateway.enabled needs the default per-call HTTP transport")
        self._gateway_url = None
        if gateway_url is not None:
            parsed = urlsplit(gateway_url.strip())
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.query or parsed.fragment:
                raise ValueError("gateway.url must be an http(s) origin")
            self._gateway_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))
        if not isinstance(control_token_env, str) or not control_token_env.strip():
            raise ValueError("gateway.control_token_env must name an environment variable")
        self.inner = inner
        self._token_env = control_token_env.strip()

    def __call__(self, action: HttpAction) -> RawResponse:
        token = os.environ.get(self._token_env, "")
        if not token:
            raise RuntimeError("gateway control token is not set")  # the boundary turns this into transport_failed
        identification = {CONTROL_HEADER: token}
        if action.action_id:
            identification[ACTION_ID_HEADER] = action.action_id
        if self._gateway_url:
            target_origin = urlsplit(action.url)
            identification[UPSTREAM_ORIGIN_HEADER] = urlunsplit(
                (target_origin.scheme, target_origin.netloc, "", "", "")
            )
        session = GatewaySession(identification)
        try:
            wire_action = action
            if self._gateway_url:
                target = urlsplit(action.url)
                gateway = urlsplit(self._gateway_url)
                wire_action = replace(action, url=urlunsplit((gateway.scheme, gateway.netloc,
                                                              target.path or "/", target.query, "")))
            one_request = RequestsHttpTransport(timeout_seconds=self.inner.timeout_seconds,
                                                body_limit=self.inner.body_limit, session=session)
            raw = one_request(wire_action)
            marker = next(
                (value for name, value in (raw.headers or ())
                 if name.casefold() == GATEWAY_UPSTREAM_STATUS_HEADER.casefold()),
                None,
            )
            headers = tuple(
                (name, value) for name, value in (raw.headers or ())
                if name.casefold() != GATEWAY_UPSTREAM_STATUS_HEADER.casefold()
            ) if raw.headers is not None else None
            if marker == "unavailable":
                return replace(raw, headers=headers, response_source="gateway",
                               communication_status="upstream_unavailable")
            if marker == "blocked":
                return replace(raw, headers=headers, response_source="gateway",
                               communication_status="policy_blocked")
            if marker == "response":
                return replace(raw, headers=headers, response_source="target",
                               communication_status="response_received")
            return replace(raw, headers=headers)
        finally:
            session.close()

    def __repr__(self) -> str:
        return f"GatewayTransport(token_env={self._token_env!r})"


def wrap_gateway_transport(config: dict[str, Any], inner: Any) -> Any:
    """``inner`` unchanged unless the config has ``gateway: {enabled: true}``."""
    gateway = config.get("gateway") if isinstance(config, dict) else None
    if gateway is None:
        return inner
    if not isinstance(gateway, dict):
        raise TypeError("gateway must be a mapping")
    if gateway.get("enabled") is not True:
        return inner
    unknown = set(gateway) - {"enabled", "url", "control_token_env"}
    if unknown:
        raise ValueError(f"unsupported gateway fields: {sorted(unknown)}")
    gateway_url = gateway.get("url")
    if gateway_url is not None and not isinstance(gateway_url, str):
        raise ValueError("gateway.url must be a string")
    return GatewayTransport(inner, gateway_url=gateway_url,
                            control_token_env=gateway.get("control_token_env", _DEFAULT_TOKEN_ENV))
