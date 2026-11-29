"""Original-evidence parser for historical ARTEX investigation exports.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
investigation/parse.go (GNU AGPL v3).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from tempera_defense.investigation import (
    MAX_EVENTS,
    MAX_RECORD_BYTES,
    MAX_ROWS,
    MAX_UPLOAD_BYTES,
    Collection,
    Event,
    FileEvidence,
    InputFile,
    Mapping,
    Scope,
    _event_target_parts,
    match_path,
    match_target,
    normalized_path,
    validate_mapping,
    validate_scope,
)


@dataclass(frozen=True)
class _Number:
    token: str


_RFC3339 = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})\Z"
)
_MISSING = object()


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError("중복 JSON 필드가 있습니다: " + key)
        result[key] = value
    return result


def _depth(value: Any, level: int = 0) -> None:
    if level > 64:
        raise ValueError("JSON 중첩 깊이는 64단계 이하여야 합니다")
    if isinstance(value, dict):
        for item in value.values():
            _depth(item, level + 1)
    elif isinstance(value, list):
        for item in value:
            _depth(item, level + 1)


def _object(raw: str) -> dict[str, Any]:
    try:
        value = json.loads(raw, object_pairs_hook=_pairs,
                           parse_int=_Number, parse_float=_Number,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        _depth(value)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("JSON 구문을 해석할 수 없습니다") from exc
    if not isinstance(value, dict):
        raise TypeError("이벤트는 JSON 객체여야 합니다")
    return value


def _rows(file: InputFile) -> Iterator[tuple[dict[str, Any], str, int]]:
    content = file.content.removeprefix("\ufeff")
    if file.name.lower().endswith(".csv"):
        reader = csv.reader(io.StringIO(content, newline=""), strict=True)
        try:
            header = next(reader)
        except StopIteration:
            return
        except csv.Error as exc:
            raise ValueError("CSV 헤더를 읽을 수 없습니다") from exc
        if any(not key for key in header) or len(set(header)) != len(header):
            raise ValueError("CSV 헤더에 빈 필드 또는 중복 필드가 있습니다")
        lines = content.splitlines(keepends=True)
        previous_line = reader.line_num
        try:
            for values in reader:
                line = previous_line + 1
                raw = "".join(lines[previous_line:reader.line_num])
                previous_line = reader.line_num
                if len(values) != len(header):
                    raise ValueError("CSV 행 형식이 올바르지 않습니다")
                if len(raw.encode()) > MAX_RECORD_BYTES:
                    raise ValueError("이벤트 하나는 128 KiB 이하여야 합니다")
                yield dict(zip(header, values, strict=True)), raw, line
        except csv.Error as exc:
            raise ValueError("CSV 행 형식이 올바르지 않습니다") from exc
        return
    stripped = content.strip()
    if stripped.startswith("["):
        decoder = json.JSONDecoder(object_pairs_hook=_pairs,
                                   parse_int=_Number, parse_float=_Number)
        try:
            if not stripped.endswith("]"):
                raise ValueError
            pos = content.index("[") + 1
            while True:
                pos += len(content[pos:]) - len(content[pos:].lstrip())
                if content[pos] == "]":
                    if content[pos + 1:].strip():
                        raise ValueError("JSON 배열 뒤에 추가 내용이 있습니다")
                    return
                start = pos
                value, pos = decoder.raw_decode(content, pos)
                raw = content[start:pos]
                if len(raw.encode()) > MAX_RECORD_BYTES:
                    raise ValueError("이벤트 하나는 128 KiB 이하여야 합니다")
                _depth(value)
                if not isinstance(value, dict):
                    raise TypeError("이벤트는 JSON 객체여야 합니다")
                yield value, raw, content.count("\n", 0, start) + 1
                pos += len(content[pos:]) - len(content[pos:].lstrip())
                if content[pos] == ",":
                    pos += 1
                    if content[pos:].lstrip().startswith("]"):
                        raise ValueError("JSON 배열 항목이 올바르지 않습니다")
                elif content[pos] != "]":
                    raise ValueError("JSON 배열 항목이 올바르지 않습니다")
        except (IndexError, json.JSONDecodeError) as exc:
            raise ValueError("JSON 배열 항목이 올바르지 않습니다") from exc
    if stripped.startswith("{"):
        try:
            value = _object(stripped)
        except ValueError:
            pass
        else:
            if len(stripped.encode()) > MAX_RECORD_BYTES:
                raise ValueError("이벤트 하나는 128 KiB 이하여야 합니다")
            yield value, stripped, content.count("\n", 0, content.index("{")) + 1
            return
    for line, raw in enumerate(content.splitlines(), 1):
        if not raw.strip():
            continue
        if len(raw.encode()) > MAX_RECORD_BYTES:
            raise ValueError("이벤트 하나는 128 KiB 이하여야 합니다")
        try:
            yield _object(raw), raw, line
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{line}행 JSON 형식 오류: {exc}") from exc


def _lookup(fields: dict[str, Any] | None, key: str) -> Any:
    if not fields or not key:
        return _MISSING
    if key in fields:
        return fields[key]
    value: Any = fields
    for component in key.split("."):
        if not isinstance(value, dict) or component not in value:
            return _MISSING
        value = value[component]
    return value


def _scalar(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, _Number):
        return value.token
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    raise ValueError("값이 스칼라가 아닙니다")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TypeError("값이 문자열이 아닙니다")
    return value


def _time(value: Any) -> datetime:
    raw = _scalar(value)
    if not raw:
        raise ValueError("시각 누락")
    if _RFC3339.fullmatch(raw):
        try:
            parsed = datetime.fromisoformat(raw)
            if parsed.tzinfo is not None:
                return parsed.astimezone(UTC)
        except ValueError:
            pass
    try:
        numeric = float(raw)
        if not math.isfinite(numeric) or not 0 <= numeric <= 253402300799:
            raise ValueError
        return datetime.fromtimestamp(numeric, UTC)
    except (OverflowError, ValueError) as exc:
        raise ValueError("시각 형식 오류") from exc


def _source(value: Any) -> tuple[str, bool]:
    if value is None or isinstance(value, str):
        return value or "", False
    if not isinstance(value, list) or not 1 <= len(value) <= 32:
        raise ValueError("로그 출처 메타데이터가 문자열이 아닙니다")
    if any(not isinstance(item, str) or len(item) > 4096 for item in value):
        raise ValueError("로그 출처 메타데이터가 문자열이 아닙니다")
    unique = list(dict.fromkeys(value))
    return (unique[0], False) if len(unique) == 1 else (
        json.dumps(unique, ensure_ascii=False, separators=(",", ":")), True)


def parse_files(files: list[InputFile], scope: Scope, mapping: Mapping,
                coverage_confirmed: bool, target_scope_confirmed: bool,
                known_verification_ids: list[str] | tuple[str, ...] = ()) -> Collection:
    now = datetime.now(UTC)
    validate_scope(scope, now)
    validate_mapping(mapping)
    if not 1 <= len(files) <= 20:
        raise ValueError("파일은 1~20개를 선택하세요")
    result = Collection("file", now, scope, mapping, coverage_confirmed,
                        target_scope_confirmed, complete=coverage_confirmed)
    if not coverage_confirmed:
        result.warnings.append("조사 시간·대상의 전체 조회 결과를 빠짐없이 수집했다는 확인이 없습니다.")
    result.warnings.append("파일의 출처·조회 범위는 업로더의 확인에 의존합니다. 원본 시스템의 검색 조건과 파일을 보관하세요.")
    known = {item.lower() for item in known_verification_ids if item}
    names: set[str] = set()
    hashes: set[str] = set()
    total = ambiguous = 0

    def warn(message: str) -> None:
        result.complete = False
        if len(result.warnings) < 25:
            result.warnings.append(message)

    def bad(file: str, line: int, reason: str) -> None:
        result.stats.invalid_events += 1
        warn(f"{file}:{line} {reason}")

    for item in files:
        encoded = item.content.encode("utf-8")
        total += len(encoded)
        if total > MAX_UPLOAD_BYTES:
            raise ValueError("파일 원문 합계는 8 MiB 이하여야 합니다")
        if (not item.name.strip() or len(item.name.encode()) > 255
                or any(char in item.name for char in "\x00\r\n") or item.name in names):
            raise ValueError("파일 이름을 확인하세요")
        names.add(item.name)
        if "\x00" in item.content:
            raise ValueError("파일은 NUL 문자가 없는 UTF-8 텍스트여야 합니다")
        digest = hashlib.sha256(encoded).hexdigest()
        if digest in hashes and item.content.strip():
            raise ValueError("동일한 원문 파일이 중복되었습니다")
        hashes.add(digest)
        evidence = FileEvidence(item.name, digest, len(encoded), 0, item.content)
        try:
            for fields, raw, line in _rows(item):
                evidence.rows += 1
                result.stats.total_rows += 1
                if result.stats.total_rows > MAX_ROWS:
                    raise ValueError("파일 이벤트 합계는 10000개 이하여야 합니다")
                fallback = None
                raw_value = fields.get("_raw")
                if isinstance(raw_value, str) and raw_value.strip().startswith("{"):
                    try:
                        fallback = _object(raw_value)
                    except ValueError as exc:
                        bad(item.name, line, "_raw JSON을 해석할 수 없습니다: " + str(exc))
                        continue

                def get(key: str, fields: dict[str, Any] = fields,
                        fallback: dict[str, Any] | None = fallback) -> Any:
                    value = _lookup(fields, key)
                    if value is _MISSING:
                        value = _lookup(fallback, key)
                    return None if value is _MISSING else value

                try:
                    when = _time(get(mapping.timestamp))
                except ValueError:
                    bad(item.name, line, "시각 필드를 RFC 3339 또는 Unix 초로 해석할 수 없습니다")
                    continue
                if when < scope.start or when >= scope.end:
                    result.stats.outside_window += 1
                    continue
                try:
                    target = _text(get(mapping.target))
                except (TypeError, ValueError):
                    bad(item.name, line, "대상 필드가 문자열이 아닙니다")
                    continue
                if not target:
                    result.stats.missing_target += 1
                    if not target_scope_confirmed:
                        bad(item.name, line, "대상 필드가 없으며 해당 자산만 내보냈다는 확인이 없습니다")
                        continue
                elif _event_target_parts(target) is None:
                    bad(item.name, line, "대상 호스트·URL 형식을 해석할 수 없습니다")
                    continue
                elif not match_target(target, scope.target):
                    result.stats.unrelated_target += 1
                    continue
                try:
                    path = _text(get(mapping.path))
                except (TypeError, ValueError):
                    bad(item.name, line, "요청 경로가 문자열이 아닙니다")
                    continue
                if not path and scope.path_prefix:
                    bad(item.name, line, "경로 범위 확인에 필요한 요청 경로가 없습니다")
                    continue
                if path and normalized_path(path) is None:
                    bad(item.name, line, "요청 경로를 해석할 수 없습니다")
                    continue
                if path and not match_path(path, scope.path_prefix):
                    result.stats.unrelated_path += 1
                    continue
                text_keys = (mapping.event_id, mapping.source_ip, mapping.user,
                             mapping.session, mapping.action, mapping.status,
                             mapping.verification_id, mapping.event_kind)
                try:
                    values = [_scalar(get(key)) for key in text_keys]
                    if any(len(value) > 4096 for value in values):
                        raise ValueError
                except ValueError:
                    bad(item.name, line, "선택 필드 값을 해석할 수 없습니다")
                    continue
                ref = f"{digest}:{evidence.rows}"
                try:
                    source, source_ambiguous = _source(fields.get("source"))
                    source_type = _text(fields.get("sourcetype"))
                    host = _text(fields.get("host"))
                    index = _text(fields.get("index"))
                except (TypeError, ValueError):
                    bad(item.name, line, "로그 출처 메타데이터가 문자열이 아닙니다")
                    continue
                source_key = [item.name, source_type, source, host, index]
                if source_ambiguous:
                    source_key.append(ref)
                source_key_json = json.dumps(source_key, ensure_ascii=False, separators=(",", ":"))
                byte_count = get(mapping.bytes)
                parsed_bytes = None
                if byte_count is not None and byte_count != "":
                    try:
                        bytes_text = _scalar(byte_count)
                        if not bytes_text.isdigit():
                            raise ValueError
                        parsed_bytes = int(bytes_text)
                        if parsed_bytes > 9223372036854775807:
                            raise ValueError
                    except ValueError:
                        bad(item.name, line, "전송 바이트 필드가 음이 아닌 정수가 아닙니다")
                        continue
                complete_value = get(mapping.response_complete)
                response_complete = None
                if complete_value is not None and complete_value != "":
                    if isinstance(complete_value, bool):
                        response_complete = complete_value
                    elif isinstance(complete_value, str) and complete_value.lower() in (
                            "true", "false", "1", "0", "t", "f"):
                        response_complete = complete_value.lower() in ("true", "1", "t")
                    else:
                        bad(item.name, line, "응답 완료 필드를 불리언으로 해석할 수 없습니다")
                        continue
                marker = values[6]
                known_artex = bool(marker and marker.lower() in known)
                if marker:
                    if known_artex:
                        result.stats.known_artex += 1
                    else:
                        result.stats.unrecognized_markers += 1
                if len(result.events) >= MAX_EVENTS:
                    result.stats.truncated += 1
                    result.complete = False
                    continue
                result.events.append(Event(
                    ref, values[0] or ref, when, target, path, values[1], values[2],
                    values[3], values[4], values[5], parsed_bytes, marker, known_artex,
                    values[7].lower(), response_complete, item.name, source_key_json,
                    source_ambiguous, line, raw))
                result.stats.selected += 1
                ambiguous += int(source_ambiguous)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{exc} ({item.name})") from exc
        result.files.append(evidence)
    if result.stats.truncated:
        warn(f"선택 이벤트 한도 2000건을 초과해 {result.stats.truncated}건은 분석에 포함되지 않았습니다. 기간·경로를 좁혀 다시 수집하세요.")
    if ambiguous:
        result.complete = False
        result.warnings.append(f"이벤트 {ambiguous}건의 source 필드에 서로 다른 출처 값이 있습니다. 원본과 개별 행동은 보존했으며 동일 출처의 요청 흐름 연결에서는 제외했습니다. Splunk 메타데이터와 JSON 내부 source 필드를 구분해 확인하세요.")
    if result.stats.missing_target and target_scope_confirmed:
        result.warnings.append("대상 필드가 없는 이벤트는 업로더가 확인한 자산 범위를 사용합니다. 이벤트 자체로 자산이 검증된 것은 아닙니다.")
    if result.stats.unrecognized_markers:
        result.warnings.append("알려진 ARTEX 실행과 일치하지 않는 검증 표식이 있습니다. 표식만으로 점검 트래픽에서 제외하지 않았습니다.")
    return result
