"""Splunk security source port.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
securitysource/splunk.go (GNU Affero General Public License v3).
Translated to Python on 2026-11-26. The caller integration is still in progress.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import math
import re
import ssl
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode, urlsplit

MAX_RESPONSE_BYTES = 4 << 20
MAX_ROWS = 200
MAX_LOG_STREAMS = 16
SPLUNK_OUTPUT_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%6N%z"
SOURCE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}\Z")
FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,127}\Z")
CORRELATION_NAME = re.compile(r"[A-Za-z0-9-]{16,80}\Z")


class InvalidConfig(ValueError):
    pass


class SplunkAuthError(RuntimeError):
    pass


class SplunkPermissionError(RuntimeError):
    pass


class SplunkUnavailableError(RuntimeError):
    pass


class SplunkSearchError(RuntimeError):
    pass


@dataclass(frozen=True)
class RawNumber:
    """A JSON numeric token retained without float rounding."""

    token: str

    def __str__(self) -> str:
        return self.token


@dataclass(frozen=True)
class LogStream:
    index: str
    sourcetype: str
    kind: str
    label: str = ""
    asset: str = ""


@dataclass(frozen=True)
class Config:
    base_url: str
    index: str = ""
    audit_sourcetype: str = ""
    alert_sourcetype: str = ""
    streams: tuple[LogStream, ...] = ()
    correlation_field: str = ""
    action_field: str = ""
    tls_fingerprint: str = ""


@dataclass(frozen=True)
class Credentials:
    username: str = ""
    password: str = ""
    token: str = ""


@dataclass(frozen=True)
class Query:
    correlation_id: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Event:
    id: str
    kind: str
    index: str
    sourcetype: str
    correlation_id: str
    occurred_at: datetime
    action: str
    raw: bytes
    file_name: str = ""
    line: int = 0


@dataclass
class Evidence:
    events: list[Event] = field(default_factory=list)
    complete: bool = True
    collected_at: datetime | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    warnings: list[str] = field(default_factory=list)
    upload: Any | None = None
    diagnostics: list[Any] = field(default_factory=list)


@dataclass(frozen=True)
class StreamTestResult:
    index: str
    sourcetype: str
    kind: str
    searchable: bool
    has_recent_events: bool
    detail: str


def _invalid(message: str) -> InvalidConfig:
    return InvalidConfig(f"보안 로그 연결 설정이 올바르지 않습니다: {message}")


def _safe_description(value: str, limit: int) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return len(value) <= limit and not any(ord(char) < 32 or ord(char) == 127 for char in value)


def effective_streams(config: Config) -> tuple[LogStream, ...]:
    if config.streams:
        return tuple(config.streams)
    return (
        LogStream(config.index, config.audit_sourcetype, "audit"),
        LogStream(config.index, config.alert_sourcetype, "alert"),
    )


def validate(config: Config) -> Config:
    base_url = config.base_url.strip().rstrip("/")
    if any(ord(char) < 32 or ord(char) == 127 for char in base_url):
        raise _invalid("HTTPS 관리 주소만 입력해 주세요 (경로·계정·쿼리 제외)")
    try:
        parsed = urlsplit(base_url)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise _invalid("HTTPS 관리 주소만 입력해 주세요 (경로·계정·쿼리 제외)") from exc
    if (parsed.scheme != "https" or not host or parsed.username is not None
            or parsed.password is not None or parsed.path or parsed.query or parsed.fragment
            or port == 0):
        raise _invalid("HTTPS 관리 주소만 입력해 주세요 (경로·계정·쿼리 제외)")
    if not config.streams:
        if (not SOURCE_NAME.fullmatch(config.index)
                or not SOURCE_NAME.fullmatch(config.audit_sourcetype)
                or not SOURCE_NAME.fullmatch(config.alert_sourcetype)
                or config.audit_sourcetype == config.alert_sourcetype):
            raise _invalid("인덱스와 서로 다른 감사·경보 sourcetype이 필요합니다")
    else:
        for value in (config.index, config.audit_sourcetype, config.alert_sourcetype):
            if value and not SOURCE_NAME.fullmatch(value):
                raise _invalid("이전 형식의 인덱스·sourcetype 이름을 확인해 주세요")
    streams = effective_streams(config)
    if len(streams) > MAX_LOG_STREAMS:
        raise _invalid("로그 스트림은 최대 16개까지 등록할 수 있습니다")
    seen: set[tuple[str, str]] = set()
    kinds: set[str] = set()
    normalized: list[LogStream] = []
    for stream in streams:
        current = replace(stream, label=stream.label.strip(), asset=stream.asset.strip())
        if (not SOURCE_NAME.fullmatch(current.index)
                or not SOURCE_NAME.fullmatch(current.sourcetype)
                or current.kind not in ("audit", "alert")
                or not _safe_description(current.label, 120)
                or not _safe_description(current.asset, 256)):
            raise _invalid("로그 스트림의 인덱스·sourcetype·종류·표시 이름을 확인해 주세요")
        pair = (current.index, current.sourcetype)
        if pair in seen:
            raise _invalid("중복된 로그 스트림이 있습니다")
        seen.add(pair)
        kinds.add(current.kind)
        normalized.append(current)
    if kinds != {"audit", "alert"}:
        raise _invalid("감사·경보 로그 스트림이 각각 하나 이상 필요합니다")
    if not FIELD_NAME.fullmatch(config.correlation_field) or not FIELD_NAME.fullmatch(config.action_field):
        raise _invalid("상관 ID·조치 필드 이름을 확인해 주세요")
    fingerprint = config.tls_fingerprint.strip().replace(":", "").lower()
    if fingerprint and (len(fingerprint) != 64 or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)):
        raise _invalid("인증서 SHA-256은 64자리 16진수여야 합니다")
    return replace(config, base_url=base_url, streams=tuple(normalized), tls_fingerprint=fingerprint)


def equal_config(a: Config, b: Config) -> bool:
    return (a.base_url, a.correlation_field, a.action_field, a.tls_fingerprint,
            effective_streams(a)) == (b.base_url, b.correlation_field, b.action_field,
                                      b.tls_fingerprint, effective_streams(b))


def validate_credentials(auth: Credentials) -> None:
    if auth.token:
        if (auth.username or auth.password or len(auth.token) > 8192
                or any(char in auth.token for char in "\r\n\x00")):
            raise _invalid("토큰 또는 계정 인증 중 하나를 사용해 주세요")
    elif (not auth.username or not auth.password or len(auth.username) > 256
          or len(auth.password) > 8192 or any(char in auth.username for char in ":\r\n\x00")
          or "\x00" in auth.password):
        raise _invalid("연결 계정과 비밀번호가 필요합니다")


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise _invalid("시각에는 시간대가 필요합니다")
    return value.astimezone(UTC)


def validate_query(query: Query, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    start, end = _utc(query.start), _utc(query.end)
    if (not CORRELATION_NAME.fullmatch(query.correlation_id) or start >= end
            or end - start > timedelta(hours=24) or end > now + timedelta(seconds=5)):
        raise _invalid("실행 식별자 또는 조회 시간 범위를 확인해 주세요 (최대 24시간)")


def deduplicate_fields(*fields: str) -> str:
    unique = dict.fromkeys(value for value in fields if value)
    if not unique:
        return ""
    return " | eval " + ", ".join(f'"{name}"=mvdedup(\'{name}\')' for name in unique)


def _epoch(value: datetime) -> str:
    return f"{_utc(value).timestamp():.6f}"


def fetch_form(config: Config, stream: LogStream, query: Query) -> dict[str, str]:
    config = validate(config)
    validate_query(query)
    if stream not in config.streams:
        raise _invalid("설정되지 않은 로그 스트림입니다")
    search = (f'search index="{stream.index}" sourcetype="{stream.sourcetype}"'
              f' | spath{deduplicate_fields(config.correlation_field, config.action_field)}'
              f' | where \'{config.correlation_field}\' = "{query.correlation_id}"'
              f' | head {MAX_ROWS + 1}')
    return {"search": search, "output_mode": "json", "output_time_format": SPLUNK_OUTPUT_TIME_FORMAT,
            "earliest_time": _epoch(query.start), "latest_time": _epoch(query.end), "preview": "false"}


def _request(config: Config, auth: Credentials, path: str, form: dict[str, str] | None = None,
             *, timeout: float = 20) -> bytes:
    """Read one fixed Splunk management endpoint without redirects or proxies."""
    config = validate(config)
    validate_credentials(auth)
    parsed = urlsplit(config.base_url)
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if config.tls_fingerprint:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    connection = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443,
                                             context=context, timeout=timeout)
    headers = {"Accept": "application/json"}
    if auth.token:
        headers["Authorization"] = "Bearer " + auth.token
    else:
        import base64
        encoded = base64.b64encode(f"{auth.username}:{auth.password}".encode()).decode("ascii")
        headers["Authorization"] = "Basic " + encoded
    body = None
    if form is not None:
        body = urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        connection.connect()
        if config.tls_fingerprint:
            from cryptography import x509

            der = connection.sock.getpeercert(binary_form=True)
            cert = x509.load_der_x509_certificate(der)
            digest = hashlib.sha256(der).hexdigest()
            now = datetime.now(UTC)
            if (not hmac.compare_digest(digest, config.tls_fingerprint)
                    or not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc):
                raise SplunkUnavailableError("서버 인증서가 저장된 핀과 일치하지 않거나 만료됐습니다")
        connection.request("POST" if form is not None else "GET", path, body=body, headers=headers)
        response = connection.getresponse()
        if response.status == 401:
            raise SplunkAuthError("Splunk 인증에 실패했습니다")
        if response.status == 403:
            raise SplunkPermissionError("Splunk 조회 권한이 없습니다")
        if response.status >= 500:
            raise SplunkUnavailableError("Splunk 연결 또는 서비스에 실패했습니다")
        if response.status != 200:
            raise SplunkSearchError(f"Splunk 조회가 HTTP {response.status}로 거절됐습니다")
        payload = response.read(MAX_RESPONSE_BYTES + 1)
        if len(payload) > MAX_RESPONSE_BYTES:
            raise SplunkSearchError("Splunk 응답이 4 MiB를 초과했습니다")
        return payload
    except (OSError, TimeoutError, ssl.SSLError) as exc:
        raise SplunkUnavailableError("Splunk 연결 또는 서비스에 실패했습니다") from exc
    finally:
        connection.close()


def test_connection(config: Config, auth: Credentials) -> None:
    payload = _request(config, auth, "/services/server/info?output_mode=json")
    try:
        value = json.loads(payload)
        if isinstance(value.get("entry"), list) and value["entry"]:
            return
    except (ValueError, AttributeError):
        pass
    raise SplunkSearchError("Splunk 서버 정보 응답을 확인하지 못했습니다")


def list_indexes(config: Config, auth: Credentials) -> list[str]:
    payload = _request(config, auth, "/services/data/indexes?output_mode=json&count=128")
    try:
        entries = json.loads(payload)["entry"]
        if not isinstance(entries, list):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise SplunkSearchError("인덱스 목록 응답 형식을 확인하지 못했습니다") from exc
    indexes: set[str] = set()
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        if isinstance(name, str) and SOURCE_NAME.fullmatch(name):
            indexes.add(name)
        if len(indexes) == 128:
            break
    return sorted(indexes)


def test_stream(config: Config, auth: Credentials, stream_index: int) -> StreamTestResult:
    """Probe one configured stream through a bounded read-only export."""
    config = validate(config)
    validate_credentials(auth)
    if stream_index < 0 or stream_index >= len(config.streams):
        raise _invalid("로그 스트림 번호를 확인해 주세요")
    stream = config.streams[stream_index]
    now = datetime.now(UTC)
    form = {
        "search": f'search index="{stream.index}" sourcetype="{stream.sourcetype}" | head 1',
        "output_mode": "json", "preview": "false",
        "earliest_time": _epoch(now - timedelta(minutes=15)),
        "latest_time": _epoch(now),
    }
    body = _request(config, auth, "/services/search/v2/jobs/export", form)
    rows = 0
    complete = True
    terminal = False
    try:
        for line in body.splitlines():
            if not line.strip():
                continue
            row = json.loads(line, parse_int=RawNumber, parse_float=RawNumber)
            if not isinstance(row, dict) or row.get("preview") or row.get("error") is not None:
                complete = False
                break
            for message in row.get("messages", []):
                kind = _text(message.get("type") if isinstance(message, dict) else None).upper()
                if kind not in ("INFO", "DEBUG"):
                    complete = False
            if row.get("result") is not None:
                if not isinstance(row["result"], dict):
                    complete = False
                    break
                rows += 1
            terminal = bool(row.get("lastrow"))
    except ValueError:
        complete = False
    if not complete or not terminal or rows > 1:
        raise SplunkSearchError("로그 스트림의 완료된 검색 결과를 확인하지 못했습니다")
    detail = ("최근 15분 이내 이벤트 1건을 확인했습니다" if rows
              else "검색은 완료됐지만 최근 15분 이내 이벤트는 없습니다")
    return StreamTestResult(stream.index, stream.sourcetype, stream.kind, True, rows == 1, detail)


def _field(value: dict[str, Any] | None, name: str) -> Any:
    if not isinstance(value, dict):
        return None
    if name in value:
        return value[name]
    current: Any = value
    for part in name.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def event_time(value: Any) -> datetime:
    if isinstance(value, (dict, list, bool)) or value is None:
        raise ValueError("시각이 올바르지 않습니다")
    raw = str(value)
    if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:?\d\d)", raw):
        normalized = raw.replace("Z", "+00:00")
        normalized = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", normalized)
        normalized = re.sub(r"\.(\d{6})\d+", r".\1", normalized)
        try:
            return datetime.fromisoformat(normalized).astimezone(UTC)
        except ValueError:
            pass
    try:
        numeric = float(raw)
        if 0 < numeric < 1e11 and math.isfinite(numeric):
            return datetime.fromtimestamp(numeric, UTC)
    except (ValueError, OverflowError):
        pass
    raise ValueError("시각이 올바르지 않습니다")


def _warn(out: Evidence, message: str) -> None:
    out.complete = False
    out.warnings.append(message)


def _go_json(value: Any) -> bytes:
    """Match Go's JSON HTML escaping before hashing and retaining a row."""
    def encode(item: Any) -> str:
        if isinstance(item, RawNumber):
            return item.token
        if isinstance(item, dict):
            return "{" + ",".join(encode(str(key)) + ":" + encode(member)
                                  for key, member in sorted(item.items())) + "}"
        if isinstance(item, list):
            return "[" + ",".join(encode(member) for member in item) + "]"
        return json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    encoded = encode(value)
    encoded = (encoded.replace("<", "\\u003c").replace(">", "\\u003e")
               .replace("&", "\\u0026").replace("\u2028", "\\u2028")
               .replace("\u2029", "\\u2029"))
    return encoded.encode("utf-8")


def parse_stream_export(payload: bytes, stream: LogStream, config: Config, query: Query,
                        out: Evidence, seen: dict[str, bytes] | None = None) -> None:
    seen = seen if seen is not None else {}
    count = 0
    last_result_complete = saw_terminal = False
    for line in payload.splitlines():
        if not line.strip():
            continue
        if len(line) > MAX_RESPONSE_BYTES:
            raise SplunkSearchError("Splunk 검색 응답이 잘렸습니다")
        try:
            row = json.loads(line, parse_int=RawNumber, parse_float=RawNumber)
            if not isinstance(row, dict):
                raise TypeError
        except (ValueError, TypeError) as exc:
            raise SplunkSearchError("Splunk 검색 응답 형식이 올바르지 않습니다") from exc
        if row.get("error") is not None:
            raise SplunkSearchError("Splunk 검색에 실패했습니다")
        for message in row.get("messages", []):
            kind = _text(message.get("type") if isinstance(message, dict) else None).upper()
            if kind in ("ERROR", "FATAL"):
                raise SplunkSearchError("Splunk 검색이 완료되지 않았습니다")
            if kind in ("WARN", "WARNING"):
                _warn(out, "Splunk가 검색 경고를 반환했습니다. 누락 여부를 확인해야 합니다")
            elif kind not in ("INFO", "DEBUG"):
                _warn(out, "Splunk 검색 진단의 종류를 확인하지 못했습니다")
        if row.get("preview"):
            _warn(out, "Splunk 미리보기 결과는 완료된 검색으로 판정하지 않습니다")
            continue
        result = row.get("result")
        if result is None:
            if row.get("lastrow"):
                saw_terminal = True
            elif not row.get("messages"):
                _warn(out, "검색 결과 형식이 확인되지 않아 판정을 보류합니다")
            continue
        if not isinstance(result, dict):
            raise SplunkSearchError("Splunk 검색 응답 형식이 올바르지 않습니다")
        count += 1
        last_result_complete, saw_terminal = bool(row.get("lastrow")), False
        if count > MAX_ROWS:
            _warn(out, f"{stream.kind} 검색이 200건을 초과하여 판정을 보류합니다")
            continue
        if "index" in result and _text(result["index"]) != stream.index:
            _warn(out, "설정된 인덱스 밖의 이벤트가 반환됐습니다")
            continue
        if "sourcetype" in result and stream.sourcetype and _text(result["sourcetype"]) != stream.sourcetype:
            _warn(out, "설정된 sourcetype 밖의 이벤트가 반환됐습니다")
            continue
        raw = None
        if isinstance(result.get("_raw"), str):
            try:
                raw = json.loads(result["_raw"])
            except ValueError:
                pass
        correlation = _field(result, config.correlation_field)
        if correlation is None:
            correlation = _field(raw, config.correlation_field)
        try:
            occurred = event_time(result.get("_time"))
        except ValueError:
            occurred = None
        if (_text(correlation) != query.correlation_id or occurred is None
                or occurred < _utc(query.start) or occurred >= _utc(query.end)):
            _warn(out, "실행 식별자 또는 조회 시각이 맞지 않는 이벤트가 반환됐습니다")
            continue
        try:
            raw_bytes = _go_json(result)
        except (TypeError, UnicodeError) as exc:
            raise SplunkSearchError("로그 원문을 보존하지 못했습니다") from exc
        if len(raw_bytes) > 128 << 10 or b"\\u0000" in raw_bytes:
            _warn(out, "보존 한도를 넘거나 지원하지 않는 문자가 있는 이벤트가 제외됐습니다")
            continue
        digest = hashlib.sha256(raw_bytes).digest()
        event_id = _text(result.get("_cd")) or digest.hex()
        event_id = f'{stream.index}:{_text(result.get("splunk_server"))}:{_text(result.get("_bkt"))}:{event_id}'
        identity = stream.kind + "\x00" + event_id
        if identity in seen:
            if seen[identity] != digest:
                _warn(out, "같은 이벤트 ID에 서로 다른 근거가 반환되어 판정을 보류합니다")
            continue
        seen[identity] = digest
        action_field = _field(result, config.action_field)
        if action_field is None:
            action_field = _field(raw, config.action_field)
        action = _text(action_field).lower()
        if action in ("block", "blocked", "deny", "denied"):
            action = "blocked"
        elif action in ("allow", "allowed", "pass", "passed"):
            action = "allowed"
        else:
            action = "unknown"
        if len(out.events) >= MAX_ROWS:
            _warn(out, "전체 로그가 200건을 초과하여 판정을 보류합니다")
            continue
        out.events.append(Event(event_id, stream.kind, stream.index, stream.sourcetype,
                                query.correlation_id, occurred, action, raw_bytes))
    if (count > 0 and not last_result_complete and not saw_terminal) or (count == 0 and not saw_terminal):
        _warn(out, "Splunk 검색의 마지막 결과 표시가 없어 조회 완료를 확인하지 못했습니다")


def fetch(config: Config, auth: Credentials, query: Query) -> Evidence:
    config = validate(config)
    validate_credentials(auth)
    validate_query(query)
    out = Evidence(window_start=_utc(query.start), window_end=_utc(query.end))
    seen: dict[str, bytes] = {}
    deadline = time.monotonic() + 60
    for stream in config.streams:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SplunkUnavailableError("Splunk 조회 기한을 초과했습니다")
        body = _request(config, auth, "/services/search/v2/jobs/export",
                        fetch_form(config, stream, query), timeout=min(20, remaining))
        parse_stream_export(body, stream, config, query, out, seen)
    out.collected_at = datetime.now(UTC)
    return out
