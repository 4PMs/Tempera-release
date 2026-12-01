"""Historical investigation scope and mapping port.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
investigation/types.go and investigation/parse.go (GNU AGPL v3).
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import unquote, urlsplit

ENGINE_VERSION = "cert-investigation-v2"
MAX_ROWS = 10000
MAX_EVENTS = 2000
MAX_UPLOAD_BYTES = 8 << 20
MAX_RECORD_BYTES = 128 << 10
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,127}\Z")
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}\Z")


@dataclass(frozen=True)
class Scope:
    target: str
    path_prefix: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Mapping:
    timestamp: str = "timestamp"
    event_id: str = "id"
    target: str = "target"
    path: str = "path"
    source_ip: str = "source_ip"
    user: str = "user"
    session: str = "session"
    action: str = "action"
    status: str = "status"
    bytes: str = "bytes"
    verification_id: str = "artex_verification_id"
    event_kind: str = "event_kind"
    response_complete: str = "response_complete"


@dataclass(frozen=True)
class InputFile:
    name: str
    content: str


@dataclass
class FileEvidence:
    name: str
    sha256: str
    bytes: int
    rows: int
    content: str


@dataclass(frozen=True)
class Event:
    ref: str
    id: str
    timestamp: datetime
    target: str
    path: str
    source_ip: str
    user: str
    session: str
    action: str
    status: str
    bytes: int | None
    verification_id: str
    known_artex: bool
    event_kind: str
    response_complete: bool | None
    file_name: str
    source: str
    source_ambiguous: bool
    line: int
    raw: str


@dataclass
class Stats:
    total_rows: int = 0
    selected: int = 0
    outside_window: int = 0
    unrelated_target: int = 0
    unrelated_path: int = 0
    invalid_events: int = 0
    missing_target: int = 0
    known_artex: int = 0
    unrecognized_markers: int = 0
    truncated: int = 0


@dataclass
class Collection:
    source_kind: str
    collected_at: datetime
    scope: Scope
    mapping: Mapping
    coverage_confirmed: bool
    target_scope_confirmed: bool
    events: list[Event] = field(default_factory=list)
    files: list[FileEvidence] = field(default_factory=list)
    complete: bool = False
    warnings: list[str] = field(default_factory=list)
    stats: Stats = field(default_factory=Stats)
    query: str = ""


def validate_mapping(mapping: Mapping) -> None:
    if not mapping.timestamp:
        raise ValueError("시각 필드 매핑이 필요합니다")
    values = tuple(vars(mapping).values())
    if any(value and not _FIELD.fullmatch(value) for value in values):
        raise ValueError("필드 이름은 영문·숫자·밑줄·점·하이픈으로 128자 이내여야 합니다")
    used = tuple(value for value in values if value)
    if len(used) != len(set(used)):
        raise ValueError("서로 다른 의미의 필드를 같은 원본 필드에 매핑할 수 없습니다")


def target_parts(value: str) -> tuple[str, str] | None:
    if not value or len(value.encode("utf-8")) > 1024 or any(char in value for char in "\r\n\t \\"):
        return None
    try:
        parsed = urlsplit("//" + value)
        host, port_number = parsed.hostname, parsed.port
    except ValueError:
        return None
    if (not parsed.netloc or not host or parsed.username is not None or parsed.password is not None
            or parsed.path or parsed.query or parsed.fragment or value.endswith(":")):
        return None
    host = host.lower().removesuffix(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not _HOST.fullmatch(host) or ".." in host:
            return None
    if port_number is not None and not 1 <= port_number <= 65535:
        return None
    port = str(port_number) if port_number is not None else ""
    return host, port


def validate_scope(scope: Scope, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    if (scope.target != scope.target.strip()
            or any(char in scope.target for char in "/?#@\\\r\n\t ")):
        raise ValueError("대상은 URL 경로 없이 호스트 이름 또는 호스트:포트로 입력하세요")
    if target_parts(scope.target) is None:
        raise ValueError("대상 호스트·포트를 확인하세요")
    path = scope.path_prefix
    if (len(path.encode("utf-8")) > 2048
            or path and (not path.startswith("/") or any(char in path for char in "?#%\\\r\n\t\x00"))):
        raise ValueError("경로 범위는 /로 시작하는 디코딩된 경로로 입력하세요 (쿼리·프래그먼트 제외)")
    if scope.start.tzinfo is None or scope.end.tzinfo is None or now.tzinfo is None:
        raise ValueError("조사 구간에는 시간대가 필요합니다")
    if (scope.start >= scope.end or scope.end - scope.start > timedelta(days=31)
            or scope.end > now):
        raise ValueError("조사 구간은 과거의 시작·종료 시각으로 최대 31일입니다")


def _event_target_parts(value: str) -> tuple[str, str] | None:
    value = value.strip()
    scheme = ""
    if "://" in value:
        try:
            parsed = urlsplit(value)
        except ValueError:
            return None
        if parsed.scheme not in ("http", "https") or parsed.username is not None:
            return None
        value, scheme = parsed.netloc, parsed.scheme
    parts = target_parts(value)
    if parts is None:
        return None
    host, port = parts
    if not port:
        port = {"http": "80", "https": "443"}.get(scheme, "")
    return host, port


def match_target(event_target: str, scope_target: str) -> bool:
    scope = target_parts(scope_target)
    event = _event_target_parts(event_target)
    return bool(scope and event and scope[0] == event[0]
                and (not scope[1] or scope[1] == event[1]))


def normalized_path(value: str) -> str | None:
    if "://" in value:
        try:
            parsed = urlsplit(value)
        except ValueError:
            return None
        if parsed.scheme not in ("http", "https"):
            return None
        value = parsed.path
    value = value.split("?", 1)[0].split("#", 1)[0]
    if re.search(r"%(?![0-9A-Fa-f]{2})", value):
        return None
    try:
        path = unquote(value, errors="strict")
    except UnicodeError:
        return None
    if not path.startswith("/") or any(char in path for char in "\x00\r\n"):
        return None
    return path


def match_path(path: str, prefix: str) -> bool:
    normalized = normalized_path(path)
    if normalized is None:
        return False
    prefix = prefix.rstrip("/")
    return not prefix or normalized == prefix or normalized.startswith(prefix + "/")


def splunk_mapping(mapping: Mapping) -> Mapping:
    """Search export time is always Splunk's canonical _time field."""
    result = replace(mapping, timestamp="_time")
    validate_mapping(result)
    return result
