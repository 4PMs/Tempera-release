"""In-memory principal-isolated HTTP sessions. Refs, not credentials, are planner-facing."""
from __future__ import annotations

import json
import os
import re
import secrets
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import ClassVar
from urllib.parse import urlsplit

import requests
from cryptography.fernet import Fernet, InvalidToken

from tempera.roe_rs.core.decision_unit import JsonMember, JsonObject


@dataclass(frozen=True)
class JsonResponseSecretExtraction:
    """Bounded top-level JSON secret extraction for an approved auth response."""

    json_key: str
    target_header: str = "Authorization"
    header_scheme: str = "Bearer"
    max_value_length: int = 4096

    FORBIDDEN_TARGET_HEADERS: ClassVar[frozenset[str]] = frozenset(
        {
            "connection",
            "content-length",
            "cookie",
            "host",
            "proxy-authorization",
            "set-cookie",
            "transfer-encoding",
            "x-tempera-action-id",
        }
    )

    def validate(self) -> None:
        if not isinstance(self.json_key, str) or not re.fullmatch(
            r"[A-Za-z0-9_.-]{1,64}", self.json_key
        ):
            raise ValueError("response secret json_key is invalid")
        if (
            not isinstance(self.target_header, str)
            or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}", self.target_header)
            or self.target_header.lower() in self.FORBIDDEN_TARGET_HEADERS
        ):
            raise ValueError("response secret target_header is not allowed")
        if not isinstance(self.header_scheme, str) or (
            self.header_scheme != ""
            and not re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]{0,31}", self.header_scheme)
        ):
            raise ValueError("response secret header_scheme is not allowed")
        if (
            isinstance(self.max_value_length, bool)
            or not isinstance(self.max_value_length, int)
            or not 1 <= self.max_value_length <= 16_384
        ):
            raise ValueError("response secret max_value_length is invalid")


class HttpSessionManager:
    def __init__(self, proxy_url: str | None = None) -> None:
        self._proxy_url = self._validate_proxy_url(proxy_url)
        anonymous = self._new_session()
        self._sessions: dict[str, requests.Session] = {"anonymous": anonymous}
        self._locks: dict[str, RLock] = {"anonymous": RLock()}
        self._origins: dict[str, tuple[str, str, int] | None] = {"anonymous": None}
        self._secret_values: set[str] = set()
        self._secret_refs: dict[str, str] = {}
        self._secret_owners: dict[str, str | None] = {}
        self._runtime_secret_headers: dict[str, set[str]] = {}
        self._credentials: dict[str, tuple[str, str]] = {}
        self._verified_principals: dict[str, str | None] = {"anonymous": None}
        self._closed = False

    @staticmethod
    def _validate_proxy_url(proxy_url: str | None) -> str | None:
        if proxy_url is None:
            return None
        parsed = urlsplit(proxy_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("proxy_url must be an absolute HTTP(S) URL")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("proxy_url must not embed credentials")
        return proxy_url

    def _new_session(self) -> requests.Session:
        session = requests.Session()
        session.trust_env = False  # Never inherit HTTP(S)_PROXY, .netrc or CA overrides.
        if self._proxy_url is not None:
            session.proxies.update({"http": self._proxy_url, "https": self._proxy_url})
        return session

    @staticmethod
    def _origin_tuple(url: str) -> tuple[str, str, int]:
        try:
            parsed = urlsplit(url)
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError as exc:
            raise ValueError("invalid session origin") from exc
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("session origin must be an absolute HTTP(S) URL")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("session origin must not embed credentials")
        return parsed.scheme, parsed.hostname.lower(), port

    def register(
        self,
        ref: str,
        *,
        origin: str | None = None,
        headers: dict[str, str] | None = None,
        cookies: dict[str, str | dict[str, object]] | None = None,
    ) -> None:
        if self._closed or not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ref):
            raise ValueError("invalid session reference")
        if ref in self._sessions:
            raise ValueError("session reference already registered")
        if (headers or cookies) and origin is None:
            raise ValueError("credential sessions require an explicit origin")
        bound_origin = self._origin_tuple(origin) if origin is not None else None
        session = self._new_session()
        registered_secrets: set[str] = set()
        if headers:
            if not all(
                isinstance(name, str)
                and isinstance(value, str)
                and chr(13) not in value
                and chr(10) not in value
                for name, value in headers.items()
            ):
                raise ValueError("session headers must be safe string values")
            session.headers.update(headers)
            registered_secrets.update(headers.values())
            registered_secrets.update(
                value[7:] for value in headers.values() if value.lower().startswith("bearer ")
            )
        if cookies:
            assert bound_origin is not None
            _, host, _ = bound_origin
            for name, specification in cookies.items():
                if not isinstance(name, str) or not name:
                    raise ValueError("cookie names must be non-empty strings")
                if isinstance(specification, str):
                    value = specification
                    path = "/"
                    secure = bound_origin[0] == "https"
                elif isinstance(specification, dict):
                    value = specification.get("value")
                    path = specification.get("path", "/")
                    secure = specification.get("secure", bound_origin[0] == "https")
                    configured_domain = specification.get("domain", host)
                    if configured_domain != host:
                        raise ValueError("cookie domain must match the bound origin host")
                else:
                    raise TypeError("cookie values must be strings or attribute mappings")
                if not isinstance(value, str) or not isinstance(path, str):
                    raise TypeError("cookie value/path must be strings")
                if not path.startswith("/"):
                    raise ValueError("cookie value/path is invalid")
                if not isinstance(secure, bool):
                    raise TypeError("cookie secure must be boolean")
                session.cookies.set(name, value, domain=host, path=path, secure=secure)
                registered_secrets.add(value)
        self._sessions[ref] = session
        self._locks[ref] = RLock()
        self._origins[ref] = bound_origin
        self._verified_principals[ref] = None
        self._secret_values.update(value for value in registered_secrets if value)

    def get(self, ref: str | None, *, url: str | None = None) -> requests.Session:
        if self._closed:
            raise ValueError("HTTP sessions already closed")
        key = ref or "anonymous"
        if key not in self._sessions:
            raise ValueError("unknown session reference")
        bound_origin = self._origins.get(key)
        if bound_origin is not None and (
            url is None or self._origin_tuple(url) != bound_origin
        ):
            raise ValueError("session reference is bound to a different origin")
        return self._sessions[key]

    @contextmanager
    def locked(self, ref: str | None, *, url: str | None = None):
        """Use one session serially so cookie updates cannot race parallel Workers."""
        key = ref or "anonymous"
        session = self.get(key, url=url)
        with self._locks[key]:
            yield session

    def register_secret(self, value: str, *, owner_session_ref: str | None = None) -> str:
        """Store a runtime-only value and return an opaque, immutable reference."""
        if self._closed or not isinstance(value, str):
            raise ValueError("secret value must be a string in an open session manager")
        if owner_session_ref is not None and owner_session_ref not in self._sessions:
            raise ValueError("unknown owner session reference")
        ref = f"tempera-secret://{secrets.token_hex(16)}"
        self._secret_refs[ref] = value
        self._secret_owners[ref] = owner_session_ref
        if value:
            self._secret_values.add(value)
        return ref

    def capture_json_response_secret(
        self,
        *,
        session_ref: str,
        response_url: str,
        body: bytes,
        profile: JsonResponseSecretExtraction,
    ) -> tuple[str, str]:
        """Move one bounded JSON token into runtime storage and the bound session."""
        profile.validate()
        session = self.get(session_ref, url=response_url)
        try:
            parsed = json.loads(
                body.decode("utf-8"),
                object_pairs_hook=lambda pairs: JsonObject(tuple(
                    JsonMember(key, child) for key, child in pairs
                )),
            )
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("auth response is not valid JSON") from exc
        if not isinstance(parsed, JsonObject):
            raise TypeError("auth response JSON must be an object")
        matches = [member.value for member in parsed.members if member.key == profile.json_key]
        if len(matches) > 1:
            raise ValueError("auth response secret key is ambiguous")
        value = matches[0] if matches else None
        if not isinstance(value, str) or not value:
            raise ValueError("auth response secret key is missing or not a string")
        if len(value) > profile.max_value_length:
            raise ValueError("auth response secret exceeds the configured bound")
        if "\r" in value or "\n" in value:
            raise ValueError("auth response secret contains unsafe header characters")
        secret_ref = self.register_secret(value, owner_session_ref=session_ref)
        header_value = (
            f"{profile.header_scheme} {value}" if profile.header_scheme else value
        )
        session.headers[profile.target_header] = header_value
        self._runtime_secret_headers.setdefault(session_ref, set()).add(
            profile.target_header
        )
        self._secret_values.add(header_value)
        return profile.json_key, secret_ref

    def resolve_secret(self, ref: str) -> str:
        if self._closed:
            raise ValueError("HTTP sessions already closed")
        try:
            return self._secret_refs[ref]
        except KeyError as exc:
            raise ValueError("unknown runtime secret reference") from exc

    def register_credentials(self, ref: str, *, username: str, password: str) -> None:
        """Register user-provided login material outside Planner-visible state."""
        if self._closed or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ref):
            raise ValueError("invalid credential reference")
        if ref in self._credentials:
            raise ValueError("credential reference already registered")
        if not isinstance(username, str) or not isinstance(password, str):
            raise TypeError("credentials must be strings")
        self._credentials[ref] = (
            self.register_secret(username),
            self.register_secret(password),
        )

    def credential_secret_refs(self, ref: str) -> tuple[str, str]:
        if self._closed:
            raise ValueError("HTTP sessions already closed")
        try:
            return self._credentials[ref]
        except KeyError as exc:
            raise ValueError("unknown credential reference") from exc

    def mark_principal_verified(self, session_ref: str, principal: str) -> None:
        if self._closed or session_ref not in self._sessions:
            raise ValueError("unknown session reference")
        if not isinstance(principal, str) or not principal or len(principal) > 512:
            raise ValueError("verified principal is invalid")
        self._verified_principals[session_ref] = principal

    def mark_principal_unverified(self, session_ref: str) -> None:
        if self._closed or session_ref not in self._sessions:
            raise ValueError("unknown session reference")
        self._verified_principals[session_ref] = None

    def verified_principal(self, session_ref: str) -> str | None:
        if self._closed or session_ref not in self._sessions:
            raise ValueError("unknown session reference")
        return self._verified_principals.get(session_ref)

    def has_bound_origin(self, session_ref: str) -> bool:
        if self._closed or session_ref not in self._sessions:
            raise ValueError("unknown session reference")
        return self._origins.get(session_ref) is not None

    def origin_of(self, session_ref: str | None) -> tuple[str, str, int] | None:
        """The (scheme, host, port) a session reference is bound to, or None when it is
        unknown, closed, or the unbound anonymous session. Used only to attribute a captured
        session/credential to the asset it was captured at; it never grants or widens access."""
        if self._closed or session_ref is None or session_ref not in self._sessions:
            return None
        return self._origins.get(session_ref)

    def clear_transient_secrets(self, session_ref: str) -> None:
        """Invalidate CSRF/nonce refs previously captured for one session."""
        if self._closed or session_ref not in self._sessions:
            raise ValueError("unknown session reference")
        owned_refs = [
            key for key, owner in self._secret_owners.items() if owner == session_ref
        ]
        for secret_ref in owned_refs:
            self._secret_refs.pop(secret_ref, None)
            self._secret_owners.pop(secret_ref, None)
        session = self._sessions[session_ref]
        for header_name in self._runtime_secret_headers.pop(session_ref, set()):
            session.headers.pop(header_name, None)

    def discard(self, ref: str) -> None:
        """Discard one authenticated session and its transient session-owned secrets."""
        if ref == "anonymous":
            raise ValueError("anonymous session cannot be discarded")
        session = self._sessions.get(ref)
        if session is None:
            raise ValueError("unknown session reference")
        self.clear_transient_secrets(ref)
        self._sessions.pop(ref)
        self._locks.pop(ref, None)
        session.cookies.clear()
        session.headers.clear()
        session.close()
        self._origins.pop(ref, None)
        self._runtime_secret_headers.pop(ref, None)
        self._verified_principals.pop(ref, None)

    def secret_values(self) -> tuple[str, ...]:
        """Runtime-only values for redaction; never serialize this collection."""
        if self._closed:
            return ()
        return tuple(sorted(self._secret_values, key=len, reverse=True))

    def save_encrypted(self, path: Path, key: str | bytes) -> None:
        """Persist resumable session state encrypted; plaintext secrets never reach the artifact."""
        if self._closed:
            raise ValueError("HTTP sessions already closed")
        state = {
            "version": 1,
            "sessions": {
                ref: {
                    "origin": list(self._origins.get(ref)) if self._origins.get(ref) is not None else None,
                    "headers": dict(session.headers),
                    "cookies": [
                        {
                            "name": cookie.name,
                            "value": cookie.value,
                            "domain": cookie.domain,
                            "path": cookie.path,
                            "secure": cookie.secure,
                        }
                        for cookie in session.cookies
                    ],
                    "verified_principal": self._verified_principals.get(ref),
                }
                for ref, session in self._sessions.items()
            },
            "secret_refs": dict(self._secret_refs),
            "secret_owners": dict(self._secret_owners),
            "runtime_secret_headers": {
                ref: sorted(names) for ref, names in self._runtime_secret_headers.items()
            },
            "credentials": {
                ref: list(values) for ref, values in self._credentials.items()
            },
        }
        token = Fernet(key.encode() if isinstance(key, str) else key).encrypt(
            json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(token)
        try:
            temporary.chmod(0o600)
        except OSError:
            pass
        os.replace(temporary, path)
        try:
            path.chmod(0o600)
        except OSError:
            pass

    def restore_encrypted(self, path: Path, key: str | bytes) -> bool:
        """Restore only state owned by this Run; configured sessions already registered take precedence."""
        if self._closed:
            raise ValueError("HTTP sessions already closed")
        if not path.is_file():
            return False
        try:
            raw = Fernet(key.encode() if isinstance(key, str) else key).decrypt(path.read_bytes())
            state = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, InvalidToken) as exc:
            raise ValueError("encrypted HTTP session state is invalid") from exc
        if not isinstance(state, dict) or state.get("version") != 1:
            raise ValueError("unsupported HTTP session state")
        sessions = state.get("sessions")
        if not isinstance(sessions, dict):
            raise ValueError("HTTP session state is malformed")
        for ref, item in sessions.items():
            if not isinstance(ref, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ref):
                continue
            if ref != "anonymous" and ref in self._sessions:
                continue
            if not isinstance(item, dict):
                continue
            origin_value = item.get("origin")
            origin = tuple(origin_value) if isinstance(origin_value, list) and len(origin_value) == 3 else None
            if origin is not None:
                if origin[0] not in ("http", "https") or not isinstance(origin[1], str) or not isinstance(origin[2], int):
                    continue
                bound_origin = (origin[0], origin[1], origin[2])
            else:
                bound_origin = None
            session = self._sessions.get(ref) or self._new_session()
            headers = item.get("headers")
            if isinstance(headers, dict) and all(isinstance(name, str) and isinstance(value, str) for name, value in headers.items()):
                session.headers.update(headers)
            cookies = item.get("cookies")
            if isinstance(cookies, list):
                for cookie in cookies:
                    if not isinstance(cookie, dict) or not isinstance(cookie.get("name"), str) or not isinstance(cookie.get("value"), str):
                        continue
                    domain = cookie.get("domain")
                    cookie_path = cookie.get("path", "/")
                    if not isinstance(domain, str) or not isinstance(cookie_path, str):
                        continue
                    session.cookies.set(cookie["name"], cookie["value"], domain=domain, path=cookie_path, secure=bool(cookie.get("secure", False)))
            self._sessions[ref] = session
            self._locks.setdefault(ref, RLock())
            self._origins[ref] = bound_origin
            self._verified_principals[ref] = item.get("verified_principal") if isinstance(item.get("verified_principal"), str) else None
        secret_refs = state.get("secret_refs")
        if isinstance(secret_refs, dict):
            self._secret_refs.update({ref: value for ref, value in secret_refs.items() if isinstance(ref, str) and isinstance(value, str)})
        secret_owners = state.get("secret_owners")
        if isinstance(secret_owners, dict):
            self._secret_owners.update({ref: owner for ref, owner in secret_owners.items() if ref in self._secret_refs and (owner is None or owner in self._sessions)})
        runtime_headers = state.get("runtime_secret_headers")
        if isinstance(runtime_headers, dict):
            self._runtime_secret_headers.update({ref: set(names) for ref, names in runtime_headers.items() if ref in self._sessions and isinstance(names, list)})
        credentials = state.get("credentials")
        if isinstance(credentials, dict):
            self._credentials.update({ref: tuple(values) for ref, values in credentials.items() if ref in self._sessions and isinstance(values, list) and len(values) == 2})
        self._secret_values.update(self._secret_refs.values())
        for session in self._sessions.values():
            self._secret_values.update(session.headers.values())
            self._secret_values.update(cookie.value for cookie in session.cookies)
        return True

    def close(self) -> None:
        for session in self._sessions.values():
            session.cookies.clear()
            session.headers.clear()
            session.close()
        self._sessions.clear()
        self._origins.clear()
        self._locks.clear()
        self._secret_values.clear()
        self._secret_refs.clear()
        self._secret_owners.clear()
        self._runtime_secret_headers.clear()
        self._credentials.clear()
        self._verified_principals.clear()
        self._closed = True
