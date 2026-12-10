"""Credentials for the target, kept in one place and handed to the gateway only.

A Run names a profile; it never carries the secret. The secret is stored here (a file next to the state database, readable by its owner only), is
written through a write-only API, and leaves this process in one direction: as environment of the gateway process that adds it to the requests it
forwards. It is not in the Run request, in any database row, in an API response or in a log line.
"""

from __future__ import annotations

import base64
import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}")
KINDS = ("bearer", "cookie", "basic", "header")
MAX_PROFILES = 64
MAX_VALUE = 8192
# Headers the gateway or the HTTP stack own: a profile may not set them.
FORBIDDEN_HEADERS = {"host", "content-length", "transfer-encoding", "connection", "x-tempera-gateway-control"}


class ProfileError(ValueError):
    pass


def _clean(value: Any, label: str) -> str:
    text = str(value if value is not None else "")
    if not text.strip():
        raise ProfileError(f"{label} is required")
    if len(text) > MAX_VALUE:
        raise ProfileError(f"{label} is too long")
    if any(ch in text for ch in "\r\n\x00"):
        raise ProfileError(f"{label} must not contain line breaks")
    return text


def build_headers(kind: str, fields: dict[str, Any]) -> dict[str, str]:
    """The headers a profile of this kind adds to every request to the target."""
    if kind == "bearer":
        return {"Authorization": f"Bearer {_clean(fields.get('token'), 'token')}"}
    if kind == "cookie":
        headers = {"Cookie": _clean(fields.get("cookie"), "cookie")}
        if fields.get("header_name") is not None or fields.get("value") is not None:
            name = _clean(fields.get("header_name"), "header_name")
            if not HEADER_NAME.fullmatch(name) or name.lower() in FORBIDDEN_HEADERS or name.lower().startswith("x-tempera-"):
                raise ProfileError("header_name is not allowed")
            headers[name] = _clean(fields.get("value"), "value")
        return headers
    if kind == "basic":
        user, password = _clean(fields.get("username"), "username"), _clean(fields.get("password"), "password")
        if ":" in user:
            raise ProfileError("username must not contain ':'")
        return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}
    if kind == "header":
        name = _clean(fields.get("header_name"), "header_name")
        if not HEADER_NAME.fullmatch(name) or name.lower() in FORBIDDEN_HEADERS or name.lower().startswith("x-tempera-"):
            raise ProfileError("header_name is not allowed")
        return {name: _clean(fields.get("value"), "value")}
    raise ProfileError(f"kind must be one of: {', '.join(KINDS)}")


class AuthProfileStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def _write(self, profiles: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(profiles, handle)
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass  # a file system without modes (Windows): the directory's own access rules apply

    @staticmethod
    def _public(name: str, profile: dict[str, Any]) -> dict[str, Any]:
        """What may be shown: the name, what kind, which headers it sets (not their values) and when it was stored."""
        return {"name": name, "kind": profile["kind"], "headers": sorted(profile["headers"]), "created_at": profile["created_at"]}

    def put(self, name: str, kind: str, fields: dict[str, Any]) -> dict[str, Any]:
        if not NAME.fullmatch(name):
            raise ProfileError("invalid profile name")
        headers = build_headers(kind, fields)
        with self._lock:
            profiles = self._read()
            if name not in profiles and len(profiles) >= MAX_PROFILES:
                raise ProfileError("too many profiles")
            profiles[name] = {"kind": kind, "headers": headers, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._write(profiles)
            return self._public(name, profiles[name])

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public(name, profile) for name, profile in sorted(self._read().items())]

    def delete(self, name: str) -> bool:
        with self._lock:
            profiles = self._read()
            if name not in profiles:
                return False
            del profiles[name]
            self._write(profiles)
            return True

    def headers(self, name: str) -> dict[str, str]:
        """The secret itself, for the gateway process only."""
        if not NAME.fullmatch(name):
            raise ProfileError("invalid profile name")
        with self._lock:
            profile = self._read().get(name)
        if profile is None:
            raise ProfileError(f"unknown auth profile: {name}")
        return dict(profile["headers"])

