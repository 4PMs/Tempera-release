"""File evidence upload port.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
securitysource/upload.go (GNU Affero General Public License v3).
Translated to Python on 2026-11-26.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from typing import Any

from tempera_defense.securitysource.splunk import (
    CORRELATION_NAME,
    FIELD_NAME,
    Event,
    Evidence,
    InvalidConfig,
    Query,
    _field,
    _go_json,
    _text,
    _utc,
    event_time,
)

MAX_UPLOAD_BYTES = 4 << 20
MAX_UPLOAD_RECORD_BYTES = 128 << 10
MAX_UPLOAD_ROWS = 5000
MAX_UPLOAD_EVENTS_PER_KIND = 200


@dataclass(frozen=True)
class FileConfig:
    label: str
    timestamp_field: str = ""
    correlation_field: str = ""
    action_field: str = ""
    event_id_field: str = ""


@dataclass(frozen=True)
class UploadFile:
    name: str
    content: str


@dataclass(frozen=True)
class FileUpload:
    audit_file: UploadFile
    coverage_start: datetime
    coverage_end: datetime
    alert_file: UploadFile | None = None
    no_alerts: bool = False
    coverage_complete: bool = False


@dataclass(frozen=True)
class Diagnostic:
    code: str
    certainty: str
    message: str
    recommendation: str
    event_ids: tuple[str, ...] = ()
    file_name: str = ""
    line: int = 0


@dataclass(frozen=True)
class UploadedFileEvidence:
    kind: str
    name: str
    sha256: str
    bytes: int
    content: str
    rows: int


@dataclass
class UploadStats:
    total_rows: int = 0
    matched: int = 0
    unrelated: int = 0
    outside_window: int = 0
    invalid_events: int = 0
    duplicate_events: int = 0
    truncated: int = 0


@dataclass
class UploadProvenance:
    config: FileConfig
    coverage_complete: bool
    no_alerts: bool
    files: list[UploadedFileEvidence] = field(default_factory=list)
    stats: UploadStats = field(default_factory=UploadStats)


def _invalid(message: str) -> InvalidConfig:
    return InvalidConfig(f"보안 로그 연결 설정이 올바르지 않습니다: {message}")


def validate_file_config(config: FileConfig) -> FileConfig:
    label = config.label.strip()
    try:
        label.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise _invalid("파일 증거 이름은 1~120자로 입력해 주세요") from exc
    if not 1 <= len(label) <= 120 or "\x00" in label:
        raise _invalid("파일 증거 이름은 1~120자로 입력해 주세요")
    fields = (
        (config.timestamp_field, "timestamp"),
        (config.correlation_field, "artex_verification_id"),
        (config.action_field, "action"),
        (config.event_id_field, "id"),
    )
    values = tuple(value.strip() or fallback for value, fallback in fields)
    if any(not FIELD_NAME.fullmatch(value) for value in values):
        raise _invalid("필드 이름은 영문·숫자·밑줄·점·하이픈을 사용해 128자 이내로 입력해 주세요")
    if len(set(values)) != 4:
        raise _invalid("시각·실행 UUID·조치·이벤트 ID는 서로 다른 필드에 매핑해 주세요")
    return FileConfig(label, *values)


def _diagnostic(out: Evidence, code: str, message: str, recommendation: str,
                incomplete: bool = False, **details: Any) -> None:
    out.diagnostics.append(Diagnostic(code, "observed", message, recommendation, **details))
    if incomplete:
        out.complete = False
        out.warnings.append(message)


def _json_value(value: Any, depth: int = 0, count: list[int] | None = None) -> Any:
    if count is None:
        count = [0]
    count[0] += 1
    if depth > 16 or count[0] > 4096:
        raise _invalid("JSON 중첩 또는 값 개수가 한도를 넘습니다")
    if isinstance(value, dict):
        return {key: _json_value(item, depth + 1, count) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_value(item, depth + 1, count) for item in value]
    if isinstance(value, str):
        try:
            size = len(value.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise _invalid("JSON 문자열은 완전한 UTF-8이어야 합니다") from exc
        if "\x00" in value or size > MAX_UPLOAD_RECORD_BYTES:
            raise _invalid("JSON 문자열은 NUL 없이 128 KiB 이하여야 합니다")
    return value


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        try:
            size = len(key.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise _invalid("JSON 필드 이름은 완전한 UTF-8이어야 합니다") from exc
        if "\x00" in key or size > 128:
            raise _invalid("JSON 필드 이름은 NUL 없이 128바이트 이하여야 합니다")
        if key in result:
            raise _invalid("중복된 JSON 필드 이름은 허용하지 않습니다")
        result[key] = value
    return result


def _number(token: str) -> Any:
    from tempera_defense.securitysource.splunk import RawNumber

    if len(token) > 256:
        raise _invalid("숫자 값은 256바이트 이하여야 합니다")
    if "e" in token.lower():
        exponent = int(token.lower().partition("e")[2])
        if exponent < -1000 or exponent > 1000:
            raise _invalid("숫자의 지수는 -1000~1000 범위여야 합니다")
    return RawNumber(token)


def _constant(_token: str) -> Any:
    raise _invalid("JSON 숫자가 올바르지 않습니다")


_DECODER = json.JSONDecoder(object_pairs_hook=_pairs, parse_int=_number,
                            parse_float=_number, parse_constant=_constant)


def _decode_json(raw: str) -> dict[str, Any]:
    try:
        value, end = _DECODER.raw_decode(raw.lstrip(" \r\n\t"))
    except (ValueError, RecursionError) as exc:
        raise _invalid("JSON 문법이 올바르지 않습니다") from exc
    if raw.lstrip(" \r\n\t")[end:].strip():
        raise _invalid("JSON 객체 뒤에 추가 데이터가 있습니다")
    if not isinstance(value, dict):
        raise _invalid("JSONL의 각 행은 JSON 객체여야 합니다")
    return _json_value(value)


def _rows(file: UploadFile) -> Iterator[tuple[dict[str, Any], int]]:
    content = file.content.removeprefix("\ufeff")
    trimmed = content.strip()
    if not trimmed:
        return
    extension = PurePath(file.name).suffix.lower()
    if extension == ".csv" or (extension not in (".json", ".jsonl", ".ndjson")
                               and not trimmed.startswith(("{", "["))
                               and "," in trimmed.split("\n", 1)[0]):
        reader = csv.reader(io.StringIO(content, newline=""), strict=True)
        try:
            header = next(reader)
        except (StopIteration, csv.Error) as exc:
            raise _invalid("CSV 첫 행에는 256개 이하의 고유한 필드 이름이 필요합니다") from exc
        if (not header or len(header) > 256 or len(set(header)) != len(header)
                or any(not key or len(key.encode("utf-8")) > 128 for key in header)):
            raise _invalid("CSV 필드 이름이 비어 있거나 중복되거나 128바이트를 넘습니다")
        if len(",".join(header).encode("utf-8")) > MAX_UPLOAD_RECORD_BYTES:
            raise _invalid("CSV 첫 행에는 256개 이하의 고유한 필드 이름이 필요합니다")
        while True:
            line = reader.line_num + 1
            try:
                row = next(reader)
            except StopIteration:
                break
            except csv.Error as exc:
                raise _invalid("CSV 인용부호 또는 열 개수가 올바르지 않습니다") from exc
            if len(row) != len(header):
                raise _invalid("CSV 인용부호 또는 열 개수가 올바르지 않습니다")
            if len(",".join(row).encode("utf-8")) > MAX_UPLOAD_RECORD_BYTES:
                raise _invalid("CSV 이벤트 하나는 128 KiB 이하여야 합니다")
            yield dict(zip(header, row, strict=True)), line
        return
    if extension not in (".json", ".jsonl", ".ndjson") and not trimmed.startswith(("{", "[")):
        raise _invalid("JSON 객체 배열·JSONL 또는 쉼표로 구분된 CSV 파일이 필요합니다")
    if trimmed.startswith("["):
        start = content.index("[") + 1
        position = start
        after_comma = False
        while True:
            position = _skip_space(content, position)
            if position < len(content) and content[position] == "]":
                if after_comma:
                    raise _invalid("JSON 배열 문법이 올바르지 않습니다")
                if content[position + 1:].strip():
                    raise _invalid("JSON 배열 뒤에 추가 데이터가 있습니다")
                return
            line = content.count("\n", 0, position) + 1
            try:
                value, end = _DECODER.raw_decode(content, position)
            except (ValueError, RecursionError) as exc:
                raise _invalid("JSON 배열 문법이 올바르지 않습니다") from exc
            if len(content[position:end].encode("utf-8")) > MAX_UPLOAD_RECORD_BYTES:
                raise _invalid("이벤트 하나는 128 KiB 이하여야 합니다")
            if not isinstance(value, dict):
                raise _invalid("JSON 배열의 각 이벤트는 객체여야 합니다")
            yield _json_value(value), line
            after_comma = False
            position = _skip_space(content, end)
            if position >= len(content) or content[position] not in ",]":
                raise _invalid("JSON 배열이 완전하지 않습니다")
            if content[position] == "]":
                if content[position + 1:].strip():
                    raise _invalid("JSON 배열 뒤에 추가 데이터가 있습니다")
                return
            position += 1
            after_comma = True
    else:
        for line, raw in enumerate(content.splitlines(), 1):
            if raw.strip():
                if len(raw.encode("utf-8")) > MAX_UPLOAD_RECORD_BYTES:
                    raise _invalid("이벤트 하나는 128 KiB 이하여야 합니다")
                yield _decode_json(raw), line


def _skip_space(raw: str, index: int) -> int:
    while index < len(raw) and raw[index] in " \r\n\t":
        index += 1
    return index


def parse_upload(config: FileConfig, upload: FileUpload, query: Query) -> Evidence:
    config = validate_file_config(config)
    now = datetime.now(UTC)
    try:
        start, end = _utc(query.start), _utc(query.end)
        coverage_start, coverage_end = _utc(upload.coverage_start), _utc(upload.coverage_end)
    except InvalidConfig as exc:
        raise _invalid("실행 식별자와 조회 시간 범위를 확인해 주세요 (최대 24시간)") from exc
    if (not CORRELATION_NAME.fullmatch(query.correlation_id) or start >= end
            or end - start > timedelta(hours=24) or end > now + timedelta(seconds=5)):
        raise _invalid("실행 식별자와 조회 시간 범위를 확인해 주세요 (최대 24시간)")
    if (coverage_start >= coverage_end or coverage_end - coverage_start > timedelta(hours=24)
            or coverage_end > now):
        raise _invalid("파일의 수집 구간은 과거의 시작·종료 시각으로 지정해 주세요 (최대 24시간)")
    if upload.alert_file and upload.no_alerts:
        raise _invalid("경보 파일 업로드와 경보 없음 확인 중 하나만 선택해 주세요")
    files = [("audit", upload.audit_file)]
    if upload.alert_file is not None:
        files.append(("alert", upload.alert_file))
    try:
        sizes = [len(item.content.encode("utf-8")) for _, item in files]
    except UnicodeEncodeError as exc:
        raise _invalid("파일 원문은 NUL 문자가 없는 UTF-8 텍스트여야 합니다") from exc
    if sum(sizes) > MAX_UPLOAD_BYTES:
        raise _invalid("업로드 파일 원문 합계는 4 MiB 이하여야 합니다")
    out = Evidence(collected_at=now, window_start=coverage_start, window_end=coverage_end)
    out.upload = UploadProvenance(config, upload.coverage_complete, upload.no_alerts)
    if not upload.coverage_complete:
        _diagnostic(out, "upload_coverage_unconfirmed", "업로드 로그의 수집 범위 완전성이 확인되지 않았습니다",
                    "해당 시간 구간의 감사·경보 검색 결과를 빠짐없이 내보냈는지 확인하세요", True)
    if coverage_start > start or coverage_end < end:
        _diagnostic(out, "upload_window_incomplete", "파일의 수집 구간이 실행의 전체 조회 구간을 포함하지 않습니다",
                    "실행 시작 30초 전부터 종료 후 대기 구간까지 포함하여 다시 내보내세요", True)
    if upload.alert_file is None and not upload.no_alerts:
        _diagnostic(out, "upload_alert_evidence_missing", "경보 파일 또는 해당 구간의 경보 없음 확인이 없습니다",
                    "같은 UUID와 구간으로 조회한 경보 파일을 올리거나 실제 검색 후 경보 없음을 확인하세요", True)
    if upload.no_alerts:
        _diagnostic(out, "upload_no_alerts_attested", "사용자가 해당 구간에 경보가 없음을 명시했습니다",
                    "이 확인은 자동 SIEM 조회 결과가 아닙니다. 검색 조건과 원본 검색 결과를 별도로 확인하세요")
    seen: dict[str, bytes] = {}
    counts: dict[str, int] = {}
    conflicts = unknown_actions = invalid_details = 0
    unknown_action_ids: list[str] = []
    stats = out.upload.stats
    for kind, item in files:
        try:
            name_bytes = item.name.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise _invalid("파일 이름은 비어 있지 않은 UTF-8 문자열이어야 하며 255바이트 이하여야 합니다") from exc
        if (not item.name.strip() or len(name_bytes) > 255
                or any(char in item.name for char in "\x00\r\n")):
            raise _invalid("파일 이름은 비어 있지 않은 UTF-8 문자열이어야 하며 255바이트 이하여야 합니다")
        if "\x00" in item.content:
            raise _invalid("파일 원문은 NUL 문자가 없는 UTF-8 텍스트여야 합니다")
        rows = 0
        for fields, line in _rows(item):
            rows += 1
            stats.total_rows += 1
            if stats.total_rows > MAX_UPLOAD_ROWS:
                raise _invalid("파일의 이벤트 합계는 5000개 이하여야 합니다")

            def invalid(code: str, field_name: str, message: str,
                        _file_name: str = item.name, _line: int = line) -> None:
                nonlocal invalid_details
                stats.invalid_events += 1
                if invalid_details < 10:
                    invalid_details += 1
                    _diagnostic(out, code, f"필드 {field_name}: {message}",
                                "해당 파일·행의 원문과 실행 당시 필드 매핑을 확인하세요. 이 관측만으로 수집기나 장비 고장을 단정할 수 없습니다",
                                file_name=_file_name, line=_line)

            correlation = _field(fields, config.correlation_field)
            if correlation is None or correlation == "":
                invalid("upload_missing_correlation", config.correlation_field, "실행 UUID가 없거나 비어 있습니다")
                continue
            if not isinstance(correlation, str):
                invalid("upload_invalid_correlation", config.correlation_field, "실행 UUID가 문자열이 아닙니다")
                continue
            if correlation != query.correlation_id:
                stats.unrelated += 1
                continue
            timestamp = _field(fields, config.timestamp_field)
            if timestamp is None:
                invalid("upload_missing_timestamp", config.timestamp_field, "이벤트 시각이 없습니다")
                continue
            try:
                occurred = event_time(timestamp)
            except ValueError:
                invalid("upload_invalid_timestamp", config.timestamp_field,
                        "시각을 RFC 3339 또는 Unix 초로 해석할 수 없습니다")
                continue
            if occurred < start or occurred >= end or occurred < coverage_start or occurred >= coverage_end:
                stats.outside_window += 1
                continue
            raw = _go_json(fields)
            if len(raw) > MAX_UPLOAD_RECORD_BYTES:
                raise _invalid("정규화한 이벤트 하나는 128 KiB 이하여야 합니다")
            digest = hashlib.sha256(raw).digest()
            event_id = _field(fields, config.event_id_field)
            from tempera_defense.securitysource.splunk import RawNumber

            if event_id is None:
                event_id = ""
            elif isinstance(event_id, RawNumber):
                event_id = event_id.token
            elif not isinstance(event_id, str):
                invalid("upload_invalid_event_id", config.event_id_field, "이벤트 ID가 문자열 또는 숫자가 아닙니다")
                continue
            if not event_id:
                event_id = "sha256:" + digest.hex()
            if len(event_id.encode("utf-8")) > 1024:
                invalid("upload_invalid_event_id", config.event_id_field, "이벤트 ID가 1024바이트를 넘습니다")
                continue
            key = kind + ":" + event_id
            if key in seen:
                stats.duplicate_events += 1
                if seen[key] != digest:
                    conflicts += 1
                continue
            seen[key] = digest
            if counts.get(kind, 0) >= MAX_UPLOAD_EVENTS_PER_KIND:
                stats.truncated += 1
                continue
            action = _text(_field(fields, config.action_field)).lower()
            if action in ("block", "blocked", "deny", "denied"):
                action = "blocked"
            elif action in ("allow", "allowed", "pass", "passed"):
                action = "allowed"
            else:
                action = "unknown"
            if kind == "audit" and action == "unknown":
                unknown_actions += 1
                if len(unknown_action_ids) < 20:
                    unknown_action_ids.append(event_id)
            out.events.append(Event(event_id, kind, "", "", correlation, occurred, action, raw,
                                    item.name, line))
            counts[kind] = counts.get(kind, 0) + 1
            stats.matched += 1
        out.upload.files.append(UploadedFileEvidence(kind, item.name,
                                hashlib.sha256(item.content.encode("utf-8")).hexdigest(),
                                len(item.content.encode("utf-8")), item.content, rows))
    if len(out.upload.files) == 2 and out.upload.files[0].bytes > 0 and out.upload.files[0].sha256 == out.upload.files[1].sha256:
        _diagnostic(out, "upload_duplicate_sources", "감사 파일과 경보 파일의 원문이 같습니다. 감사 로그의 복사본만으로 탐지 경보를 확인할 수 없습니다",
                    "실제 탐지 시스템에서 별도로 내보낸 경보 파일을 선택하세요. 서로 다른 파일도 출처의 진위까지 자동 검증되지는 않습니다", True)
    if stats.invalid_events:
        _diagnostic(out, "upload_invalid_events", f"UUID·시각·이벤트 ID를 확인할 수 없는 이벤트 {stats.invalid_events}개가 제외됐습니다",
                    "파일 필드 매핑과 시각 형식을 확인하세요. 필드 누락만으로 수집기 고장을 단정할 수 없습니다", True)
    if stats.unrelated:
        _diagnostic(out, "upload_other_execution", f"다른 실행 UUID의 이벤트 {stats.unrelated}개가 제외됐습니다",
                    "선택한 실행의 UUID가 원본 요청과 감사·경보 로그에 동일하게 기록됐는지 확인하세요")
    if stats.outside_window:
        _diagnostic(out, "upload_outside_window", f"조회 또는 파일 수집 구간 밖의 이벤트 {stats.outside_window}개가 제외됐습니다",
                    "로그 시각·시간대와 실행 및 파일 수집 구간을 확인하세요")
    if stats.duplicate_events:
        _diagnostic(out, "upload_duplicate_events", f"중복 이벤트 ID {stats.duplicate_events}개가 제외됐습니다",
                    "이벤트 ID가 출처 내에서 고유한지 확인하세요. 동일한 원문의 중복은 한 번만 셉니다")
    if conflicts:
        _diagnostic(out, "upload_conflicting_events", f"같은 이벤트 ID에 서로 다른 원문 {conflicts}개가 있어 판정을 보류합니다",
                    "충돌한 로그의 원래 출처와 이벤트 식별 필드를 확인하고 고유한 ID로 다시 내보내세요", True)
    if stats.truncated:
        _diagnostic(out, "upload_event_limit", f"종류별 200개 한도를 넘는 이벤트 {stats.truncated}개가 있어 판정을 보류합니다",
                    "동일 실행의 로그 범위와 중복 수집 여부를 확인하세요", True)
    if unknown_actions:
        _diagnostic(out, "upload_action_unknown", f"감사 이벤트 {unknown_actions}개의 차단·허용 조치를 해석할 수 없습니다",
                    "실제 정책 조치를 기록한 필드를 매핑하세요. HTTP 상태 코드로 차단 여부를 대신 판정하지 않습니다",
                    event_ids=tuple(unknown_action_ids))
    if not counts.get("audit"):
        _diagnostic(out, "upload_audit_missing", "선택한 실행과 조회 구간에 해당하는 감사 이벤트가 없습니다",
                    "파일 선택·UUID 전달·필드 매핑·시각 구간을 확인하세요. 감사 이벤트 부재만으로 미탐을 판정하지 않습니다", True)
    return out
