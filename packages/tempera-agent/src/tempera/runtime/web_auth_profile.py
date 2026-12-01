"""Typed, registrable authentication request profiles."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from tempera.executor.http_session_manager import JsonResponseSecretExtraction


@dataclass(frozen=True)
class WebAuthProfile:
    """Secret-ref-only request schema for one authentication exchange."""

    profile_id: str
    body_kind: str
    username_field: str = "username"
    password_field: str = "password"
    secret_fields: tuple[str, ...] = ()
    response_secret_extraction: JsonResponseSecretExtraction | None = None
    max_requests: int = 1

    @classmethod
    def form(
        cls,
        *,
        profile_id: str = "form",
        username_field: str = "username",
        password_field: str = "password",
        secret_fields: tuple[str, ...] = (),
        response_secret_extraction: JsonResponseSecretExtraction | None = None,
        max_requests: int = 1,
    ) -> WebAuthProfile:
        return cls(
            profile_id=profile_id,
            body_kind="form",
            username_field=username_field,
            password_field=password_field,
            secret_fields=secret_fields,
            response_secret_extraction=response_secret_extraction,
            max_requests=max_requests,
        )

    @classmethod
    def json(
        cls,
        *,
        profile_id: str = "json",
        username_field: str = "username",
        password_field: str = "password",
        secret_fields: tuple[str, ...] = (),
        response_secret_extraction: JsonResponseSecretExtraction | None = None,
        max_requests: int = 1,
    ) -> WebAuthProfile:
        return cls(
            profile_id=profile_id,
            body_kind="json",
            username_field=username_field,
            password_field=password_field,
            secret_fields=secret_fields,
            response_secret_extraction=response_secret_extraction,
            max_requests=max_requests,
        )

    def validate(self) -> None:
        if not isinstance(self.profile_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{1,64}", self.profile_id
        ):
            raise ValueError("auth profile_id is invalid")
        if self.body_kind not in {"form", "json"}:
            raise ValueError("auth profile body_kind must be form or json")
        field_names = (self.username_field, self.password_field, *self.secret_fields)
        if any(
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name)
            for name in field_names
        ):
            raise ValueError("auth profile field name is invalid")
        if len(set(field_names)) != len(field_names):
            raise ValueError("auth profile field names must be unique")
        if (
            isinstance(self.max_requests, bool)
            or not isinstance(self.max_requests, int)
            or not 1 <= self.max_requests <= 16
        ):
            raise ValueError("auth profile max_requests is invalid")
        if self.response_secret_extraction is not None:
            self.response_secret_extraction.validate()

    def to_approval_dict(self) -> dict[str, object]:
        """Return the non-secret schema covered by an exact approval."""
        self.validate()
        extraction = self.response_secret_extraction
        return {
            "profile_id": self.profile_id,
            "body_kind": self.body_kind,
            "username_field": self.username_field,
            "password_field": self.password_field,
            "secret_fields": list(self.secret_fields),
            "response_secret_extraction": (
                None
                if extraction is None
                else {
                    "json_key": extraction.json_key,
                    "target_header": extraction.target_header,
                    "header_scheme": extraction.header_scheme,
                    "max_value_length": extraction.max_value_length,
                }
            ),
            "max_requests": self.max_requests,
        }

    def fingerprint(self) -> str:
        return hashlib.sha256(
            json.dumps(
                self.to_approval_dict(),
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()


class WebAuthProfileRegistry:
    """Registry for built-in and provider-specific typed auth profiles."""

    def __init__(self) -> None:
        self._profiles: dict[str, WebAuthProfile] = {}
        self.register(WebAuthProfile.form())
        self.register(WebAuthProfile.json())

    def register(self, profile: WebAuthProfile) -> None:
        profile.validate()
        if profile.profile_id in self._profiles:
            raise ValueError("auth profile is already registered")
        self._profiles[profile.profile_id] = profile

    def get(self, profile_id: str) -> WebAuthProfile:
        try:
            return self._profiles[profile_id]
        except KeyError as exc:
            raise ValueError("unknown auth profile") from exc
