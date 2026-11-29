"""Approval-gated HTML login preparation with runtime-only credential/CSRF refs."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from tempera.executor.http_session_manager import (
    HttpSessionManager,
    JsonResponseSecretExtraction,
)
from tempera.runtime.web_auth_profile import WebAuthProfile
from tempera.state.agent_state import ActionProposal


@dataclass(frozen=True)
class _LoginControl:
    name: str
    input_type: str
    value: str | None


@dataclass(frozen=True)
class _LoginForm:
    action: str
    method: str
    controls: tuple[_LoginControl, ...]


class _LoginFormParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.forms: list[_LoginForm] = []
        self._action: str | None = None
        self._method = "GET"
        self._controls: list[_LoginControl] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "form":
            self._finish_form()
            self._action = values.get("action") or ""
            self._method = (values.get("method") or "GET").upper()
            self._controls = []
        elif tag == "input" and self._action is not None:
            name = (values.get("name") or "").strip()
            if name:
                self._controls.append(
                    _LoginControl(
                        name=name,
                        input_type=(values.get("type") or "text").lower(),
                        value=values.get("value"),
                    )
                )

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._finish_form()

    def finish(self) -> list[_LoginForm]:
        self._finish_form()
        return self.forms

    def _finish_form(self) -> None:
        if self._action is None:
            return
        self.forms.append(_LoginForm(self._action, self._method, tuple(self._controls)))
        self._action = None
        self._method = "GET"
        self._controls = []


@dataclass(frozen=True)
class WebAuthAttempt:
    action: ActionProposal
    session_ref: str
    credential_ref: str
    response_secret_extraction: JsonResponseSecretExtraction | None = None


@dataclass(frozen=True)
class WebAuthSuccessCondition:
    """Explicit response facts required before treating a login as authenticated."""

    status_codes: frozenset[int]
    location_prefix: str | None = None
    body_marker: str | None = None


@dataclass(frozen=True)
class WebAuthPrincipalVerification:
    """Bounded same-origin HTTP identity check performed after login."""

    url: str
    expected_principal: str
    method: str = "GET"
    json_key: str | None = None
    body_marker: str | None = None
    status_codes: frozenset[int] = frozenset({200})
    max_body_length: int = 8192

    def validate(self) -> None:
        parsed = urlsplit(self.url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("principal verification URL must be absolute HTTP(S)")
        if self.method not in {"GET", "HEAD", "OPTIONS"}:
            raise ValueError("principal verification method must be read-only")
        if not isinstance(self.expected_principal, str) or not self.expected_principal:
            raise ValueError("expected principal must be a non-empty string")
        if len(self.expected_principal) > 512:
            raise ValueError("expected principal exceeds the configured bound")
        if (self.json_key is None) == (self.body_marker is None):
            raise ValueError("configure exactly one principal identity matcher")
        if self.json_key is not None and not re.fullmatch(
            r"[A-Za-z0-9_.-]{1,64}", self.json_key
        ):
            raise ValueError("principal verification json_key is invalid")
        if self.body_marker is not None and "{principal}" not in self.body_marker:
            raise ValueError("principal body_marker must contain {principal}")
        if not self.status_codes or any(
            isinstance(code, bool) or not isinstance(code, int) or not 100 <= code <= 599
            for code in self.status_codes
        ):
            raise ValueError("principal verification status_codes are invalid")
        if (
            isinstance(self.max_body_length, bool)
            or not isinstance(self.max_body_length, int)
            or not 1 <= self.max_body_length <= 65_536
        ):
            raise ValueError("principal verification body bound is invalid")


@dataclass(frozen=True)
class WebAuthOutcome:
    status: str
    reason: str


class WebAuthWorkflow:
    """Prepare login actions; execution remains Runtime/approval controlled."""

    def __init__(self, session_manager: HttpSessionManager) -> None:
        self.session_manager = session_manager

    def prepare_login(
        self,
        *,
        page_url: str,
        html: str,
        credential_ref: str,
        session_ref: str,
        profile: WebAuthProfile | None = None,
        additional_secret_refs: dict[str, str] | None = None,
    ) -> WebAuthAttempt:
        self.session_manager.get(session_ref, url=page_url)
        username_ref, password_ref = self.session_manager.credential_secret_refs(
            credential_ref
        )
        supplied_secret_refs = dict(additional_secret_refs or {})

        if profile is not None:
            profile.validate()

        if profile is not None and profile.body_kind == "json":
            action_url = page_url
            active_profile = profile
            body = self._profile_body(
                active_profile,
                username_ref=username_ref,
                password_ref=password_ref,
                additional_secret_refs=supplied_secret_refs,
            )
        else:
            parser = _LoginFormParser()
            parser.feed(html)
            parser.close()
            forms = parser.finish()
            form = next(
                (
                    candidate
                    for candidate in forms
                    if candidate.method == "POST"
                    and any(
                        control.input_type == "password"
                        for control in candidate.controls
                    )
                ),
                None,
            )
            if form is None:
                raise ValueError("no supported POST login form found")

            action_url = urljoin(page_url, form.action)
            self.session_manager.get(session_ref, url=action_url)
            if profile is None:
                username_control = next(
                    (
                        control
                        for control in form.controls
                        if control.input_type in {"text", "email"}
                    ),
                    None,
                )
                password_control = next(
                    control
                    for control in form.controls
                    if control.input_type == "password"
                )
            else:
                username_control = next(
                    (
                        control
                        for control in form.controls
                        if control.name == profile.username_field
                    ),
                    None,
                )
                password_control = next(
                    (
                        control
                        for control in form.controls
                        if control.name == profile.password_field
                    ),
                    None,
                )
            if username_control is None:
                raise ValueError("login form has no configured username/email field")
            if password_control is None:
                raise ValueError("login form has no configured password field")

            self.session_manager.clear_transient_secrets(session_ref)
            hidden_refs: dict[str, str] = {}
            for control in form.controls:
                if control.input_type == "hidden" and control.value is not None:
                    hidden_refs[control.name] = self.session_manager.register_secret(
                        control.value, owner_session_ref=session_ref
                    )
            if supplied_secret_refs:
                hidden_refs.update(supplied_secret_refs)
            active_profile = WebAuthProfile.form(
                profile_id=profile.profile_id if profile is not None else "form",
                username_field=username_control.name,
                password_field=password_control.name,
                secret_fields=tuple(hidden_refs),
                response_secret_extraction=(
                    profile.response_secret_extraction if profile is not None else None
                ),
                max_requests=profile.max_requests if profile is not None else 1,
            )
            body = self._profile_body(
                active_profile,
                username_ref=username_ref,
                password_ref=password_ref,
                additional_secret_refs=hidden_refs,
            )

        parsed = urlsplit(action_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("login action must be an absolute HTTP(S) URL")
        action = ActionProposal(
            method="POST",
            url=action_url,
            reason="Submit explicitly approved HTML login form",
            risk="medium",
            may_modify_state=True,
            body_kind=active_profile.body_kind,
            body=body,
            session_ref=session_ref,
            auth_profile_fingerprint=active_profile.fingerprint(),
        )
        action.validate()
        return WebAuthAttempt(
            action=action,
            session_ref=session_ref,
            credential_ref=credential_ref,
            response_secret_extraction=active_profile.response_secret_extraction,
        )

    def _profile_body(
        self,
        profile: WebAuthProfile,
        *,
        username_ref: str,
        password_ref: str,
        additional_secret_refs: dict[str, str],
    ) -> dict[str, str]:
        if set(additional_secret_refs) != set(profile.secret_fields):
            raise ValueError("auth profile secret fields do not match supplied secret refs")
        credentials = {
            profile.username_field: username_ref,
            profile.password_field: password_ref,
        }
        body = (
            {**additional_secret_refs, **credentials}
            if profile.body_kind == "form"
            else {**credentials, **additional_secret_refs}
        )
        for value in body.values():
            if not value.startswith("tempera-secret://"):
                raise ValueError("auth profile body values must be runtime secret refs")
            self.session_manager.resolve_secret(value)
        return body

    def evaluate_login(
        self,
        attempt: WebAuthAttempt,
        execution_result: object,
        success: WebAuthSuccessCondition,
    ) -> WebAuthOutcome:
        """Confirm explicit success facts or discard the failed authenticated session."""
        response = getattr(execution_result, "response", {}) or {}
        error = getattr(execution_result, "error", None)
        status_code = response.get("status_code")
        headers = response.get("headers") or {}
        body = str(response.get("body_preview") or "")
        location = next(
            (value for key, value in headers.items() if key.lower() == "location"),
            None,
        )
        locked = any(
            marker in body.lower()
            for marker in ("account locked", "locked out", "too many attempts")
        )
        status_matches = status_code in success.status_codes
        location_matches = (
            success.location_prefix is None
            or (isinstance(location, str) and location.startswith(success.location_prefix))
        )
        body_matches = (
            success.body_marker is None or success.body_marker in body
        )
        if error is None and not locked and status_matches and location_matches and body_matches:
            self.session_manager.mark_principal_unverified(attempt.session_ref)
            return WebAuthOutcome(status="authenticated", reason="explicit success condition met")

        self.session_manager.discard(attempt.session_ref)
        if locked:
            return WebAuthOutcome(status="locked", reason="account lockout marker observed")
        if error:
            return WebAuthOutcome(status="failed", reason="login request failed")
        return WebAuthOutcome(status="failed", reason="explicit success condition not met")

    def principal_verification_action(
        self,
        *,
        session_ref: str,
        verification: WebAuthPrincipalVerification,
    ) -> ActionProposal:
        verification.validate()
        if not self.session_manager.has_bound_origin(session_ref):
            raise ValueError("principal verification requires an origin-bound session")
        self.session_manager.get(session_ref, url=verification.url)
        action = ActionProposal(
            method=verification.method,
            url=verification.url,
            reason="Verify the authenticated session principal",
            risk="low",
            may_modify_state=False,
            session_ref=session_ref,
        )
        action.validate()
        return action

    def evaluate_principal_verification(
        self,
        *,
        session_ref: str,
        execution_result: object,
        verification: WebAuthPrincipalVerification,
    ) -> WebAuthOutcome:
        verification.validate()
        self.session_manager.mark_principal_unverified(session_ref)
        error = getattr(execution_result, "error", None)
        response = getattr(execution_result, "response", {}) or {}
        if error:
            return WebAuthOutcome(
                status="unverified", reason="principal verification request failed"
            )
        status_code = response.get("status_code")
        body = str(response.get("body_preview") or "")
        if status_code not in verification.status_codes:
            return WebAuthOutcome(
                status="unverified", reason="principal verification status was not accepted"
            )
        if len(body) > verification.max_body_length:
            return WebAuthOutcome(
                status="unverified", reason="principal verification body exceeded the bound"
            )
        if any(
            marker in body.lower()
            for marker in ("account locked", "locked out", "too many attempts")
        ):
            self.session_manager.discard(session_ref)
            return WebAuthOutcome(
                status="locked", reason="account lockout marker observed during verification"
            )
        if verification.json_key is not None:
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                return WebAuthOutcome(
                    status="unverified", reason="principal verification body was not valid JSON"
                )
            actual_principal = (
                payload.get(verification.json_key) if isinstance(payload, dict) else None
            )
            matched = actual_principal == verification.expected_principal
        else:
            assert verification.body_marker is not None
            matched = verification.body_marker.replace(
                "{principal}", verification.expected_principal
            ) in body
        if not matched:
            self.session_manager.discard(session_ref)
            return WebAuthOutcome(
                status="identity_mismatch",
                reason="verified identity did not match the expected principal",
            )
        self.session_manager.mark_principal_verified(
            session_ref, verification.expected_principal
        )
        return WebAuthOutcome(
            status="verified", reason="expected principal verified by read-only identity check"
        )
