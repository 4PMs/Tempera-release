"""Bounded Splunk historical search and export port.

Source: artex_kor@556495c52ce724f02858b02d0efd61af93dcac1b,
securitysource/investigation.go (GNU Affero General Public License v3).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from tempera_defense.investigation import (
    MAX_RECORD_BYTES,
    MAX_ROWS,
    Collection,
    FileEvidence,
    InputFile,
    Mapping,
    Scope,
    splunk_mapping,
    target_parts,
    validate_mapping,
    validate_scope,
)
from tempera_defense.investigation_parse import parse_files
from tempera_defense.securitysource import splunk


@dataclass(frozen=True)
class Export:
    results_jsonl: bytes
    raw_export: bytes
    rows: int
    complete: bool
    warnings: tuple[str, ...]
    search: str


@dataclass(frozen=True)
class InvestigationFilters:
    source_ip: str = ""
    user: str = ""
    session: str = ""
    event_kind: str = ""
    path_contains: str = ""


def investigation_streams(config: splunk.Config,
                          sourcetypes: tuple[str, ...] = ()) -> tuple[splunk.LogStream, ...]:
    config = splunk.validate(config)
    if not sourcetypes:
        return config.streams
    if len(sourcetypes) > 8:
        raise splunk.InvalidConfig("조사 sourcetype은 최대 8개까지 선택할 수 있습니다")
    if len(set(sourcetypes)) != len(sourcetypes) or any(
        not splunk.SOURCE_NAME.fullmatch(name) for name in sourcetypes
    ):
        raise splunk.InvalidConfig("중복 없는 sourcetype 이름을 입력해 주세요")
    selected: list[splunk.LogStream] = []
    for name in sourcetypes:
        matched = [stream for stream in config.streams if stream.sourcetype == name]
        if matched:
            selected.extend(matched)
        else:
            indexes = dict.fromkeys(stream.index for stream in config.streams)
            selected.extend(splunk.LogStream(index, name, "") for index in indexes)
    return tuple(selected)


def investigation_literal(value: str) -> str:
    escaped = (value.replace("\\", "\\\\").replace('"', '\\"')
               .replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t"))
    return f'"{escaped}"'


def build_search(config: splunk.Config, scope: Scope, mapping: Mapping,
                 sourcetypes: tuple[str, ...] = ()) -> str:
    streams = investigation_streams(config, sourcetypes)
    if not 1 <= len(streams) <= splunk.MAX_LOG_STREAMS * 8:
        raise splunk.InvalidConfig("조사 로그 스트림 수를 확인해 주세요")
    validate_scope(scope)
    validate_mapping(mapping)
    splunk_mapping(mapping)
    if not mapping.target or (scope.path_prefix and not mapping.path):
        raise splunk.InvalidConfig("Splunk 대상 필드와 경로 범위에 필요한 경로 필드를 매핑해 주세요")
    if any(not splunk.SOURCE_NAME.fullmatch(stream.index)
           or not splunk.SOURCE_NAME.fullmatch(stream.sourcetype) for stream in streams):
        raise splunk.InvalidConfig("조사 로그 스트림 이름을 확인해 주세요")
    first_index = streams[0].index
    arms = [f'(index={investigation_literal(stream.index)} '
            f'sourcetype={investigation_literal(stream.sourcetype)})' for stream in streams]
    if all(stream.index == first_index for stream in streams):
        source_clause = (f'index={investigation_literal(first_index)} ('
                         + " OR ".join(f'sourcetype={investigation_literal(stream.sourcetype)}'
                                       for stream in streams) + ")")
    else:
        source_clause = "(" + " OR ".join(arms) + ")"

    host, port = target_parts(scope.target) or ("", "")
    authority = re.escape(host)
    if ":" in host:
        authority = r"\[" + authority + r"\]"
    else:
        authority += r"\.?"
    if not port:
        http_authority = https_authority = bare_authority = authority + r"(?::[0-9]+)?"
    else:
        port_pattern = ":0*" + port
        bare_authority = authority + port_pattern
        http_authority = (authority + r"(?::0*80)?" if port == "80" else bare_authority)
        https_authority = (authority + r"(?::0*443)?" if port == "443" else bare_authority)
    target_pattern = (r"(?i)^(?:http://" + http_authority + r"(?:[/?#].*)?|https://"
                      + https_authority + r"(?:[/?#].*)?|" + bare_authority + r")$")
    fields = (mapping.event_id, mapping.target, mapping.path, mapping.source_ip,
              mapping.user, mapping.session, mapping.action, mapping.status,
              mapping.bytes, mapping.verification_id, mapping.event_kind,
              mapping.response_complete, "_time", "sourcetype", "source", "host", "index")
    unique_fields = splunk.deduplicate_fields(*fields)
    search = ("search " + source_clause + " | spath" + unique_fields
              + f" | where match(trim(tostring('{mapping.target}')), "
              + investigation_literal(target_pattern) + ")")
    if scope.path_prefix and scope.path_prefix != "/":
        prefix = scope.path_prefix.rstrip("/")
        path_expression = (
            "urldecode(replace(replace(replace(tostring('" + mapping.path
            + "'), \"(?i)^https?://[^/?#]*\", \"\"), \"[?#].*$\", \"\"), \"[+]\", \"%2B\"))"
        )
        search += (" | where (" + path_expression + " = " + investigation_literal(prefix)
                   + " OR substr(" + path_expression + ", 1, " + str(len(prefix) + 1)
                   + ") = " + investigation_literal(prefix + "/") + ")")
    return search + f" | head {MAX_ROWS + 1}"


def build_filtered_search(config: splunk.Config, scope: Scope, mapping: Mapping,
                          filters: InvestigationFilters,
                          sourcetypes: tuple[str, ...] = ()) -> str:
    search = build_search(config, scope, mapping, sourcetypes)
    suffix = f" | head {MAX_ROWS + 1}"
    search = search.removesuffix(suffix)
    pairs = ((mapping.source_ip, filters.source_ip), (mapping.user, filters.user),
             (mapping.session, filters.session), (mapping.event_kind, filters.event_kind),
             (mapping.path, filters.path_contains))
    for field, value in pairs:
        if value and (not field or len(value.encode("utf-8")) > 256
                      or any(char in value for char in "\x00\r\n")):
            raise splunk.InvalidConfig("후속 조회 값과 원본 필드 매핑을 확인해 주세요")
    for field, value in pairs[:3]:
        if value:
            search += f" | where tostring('{field}') = {investigation_literal(value)}"
    if filters.event_kind:
        search += (f" | where lower(tostring('{mapping.event_kind}')) = "
                   + investigation_literal(filters.event_kind.lower()))
    if filters.path_contains:
        search += (f" | where match(tostring('{mapping.path}'), "
                   + investigation_literal(re.escape(filters.path_contains)) + ")")
    return search + suffix


def _space(raw: str, position: int) -> int:
    while position < len(raw) and raw[position] in " \r\n\t":
        position += 1
    return position


def _decode_envelope(line: bytes) -> tuple[dict[str, Any], bytes | None]:
    """Reject duplicate envelope keys and retain the exact result value bytes."""
    try:
        raw = line.decode("utf-8")
        decoder = json.JSONDecoder(
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()),
        )
        position = _space(raw, 0)
        if raw[position] != "{":
            raise ValueError
        position += 1
        output: dict[str, Any] = {}
        result_bytes = None
        after_comma = False
        while True:
            position = _space(raw, position)
            if raw[position] == "}":
                if after_comma:
                    raise ValueError
                position += 1
                break
            after_comma = False
            key, position = decoder.raw_decode(raw, position)
            if not isinstance(key, str) or key in output:
                raise ValueError
            position = _space(raw, position)
            if raw[position] != ":":
                raise ValueError
            position = _space(raw, position + 1)
            start = position
            value, position = decoder.raw_decode(raw, position)
            output[key] = value
            if key == "result" and value is not None:
                result_bytes = raw[start:position].encode("utf-8")
            position = _space(raw, position)
            if raw[position] == "}":
                position += 1
                break
            if raw[position] != ",":
                raise ValueError
            position += 1
            after_comma = True
        if _space(raw, position) != len(raw):
            raise ValueError
        if (("preview" in output and not isinstance(output["preview"], bool))
                or ("lastrow" in output and not isinstance(output["lastrow"], bool))
                or ("messages" in output and output["messages"] is not None
                    and (not isinstance(output["messages"], list)
                         or any(not isinstance(message, dict)
                                or not isinstance(message.get("type", ""), str)
                                for message in output["messages"])))):
            raise ValueError
        return output, result_bytes
    except (IndexError, TypeError, ValueError, UnicodeError) as exc:
        raise splunk.SplunkSearchError("Splunk 과거 로그 응답 형식이 올바르지 않습니다") from exc


def parse_export(body: bytes) -> Export:
    results: list[bytes] = []
    warnings: list[str] = []
    rows = 0
    complete = True
    last_result_complete = saw_terminal = False

    def warn(message: str) -> None:
        nonlocal complete
        complete = False
        if message not in warnings:
            warnings.append(message)

    for line in body.splitlines():
        if not line.strip():
            continue
        if len(line) > splunk.MAX_RESPONSE_BYTES:
            raise splunk.SplunkSearchError("Splunk 과거 로그 검색 응답이 잘렸습니다")
        row, result = _decode_envelope(line.strip())
        if row.get("error") is not None:
            raise splunk.SplunkSearchError("Splunk 과거 로그 검색에 실패했습니다")
        for message in row.get("messages") or []:
            kind = message.get("type", "").upper() if isinstance(message, dict) else ""
            if kind in ("ERROR", "FATAL"):
                raise splunk.SplunkSearchError("Splunk 과거 로그 검색이 완료되지 않았습니다")
            if kind in ("WARN", "WARNING"):
                warn("Splunk가 검색 경고를 반환했습니다. 조회 누락·검색 한도를 확인하세요")
            elif kind not in ("INFO", "DEBUG"):
                warn("Splunk 검색 진단의 종류를 확인하지 못했습니다")
        if row.get("preview"):
            warn("Splunk가 미리보기 결과를 반환하여 전체 수집을 확인할 수 없습니다")
            continue
        if result is None:
            if row.get("lastrow"):
                saw_terminal = True
            elif not row.get("messages"):
                warn("Splunk 검색 결과 형식을 확인하지 못한 항목이 있습니다")
            continue
        if not result.startswith(b"{"):
            raise splunk.SplunkSearchError("Splunk 과거 로그 이벤트 형식이 올바르지 않습니다")
        rows += 1
        saw_terminal = False
        last_result_complete = bool(row.get("lastrow"))
        if rows > MAX_ROWS:
            warn("Splunk 조회가 10,000건을 초과했습니다. 기간 또는 경로를 좁혀 다시 조회하세요")
            continue
        if len(result) > MAX_RECORD_BYTES:
            warn("보존 한도 128 KiB를 초과한 Splunk 이벤트가 분석에서 제외됐습니다")
            continue
        results.append(result)
    if rows > 0 and not last_result_complete and not saw_terminal:
        warn("Splunk 검색의 마지막 결과 표시가 없어 조회 완료를 확인하지 못했습니다")
    return Export(b"\n".join(results) + (b"\n" if results else b""), body, rows,
                  complete, tuple(warnings), "")


def fetch_export(config: splunk.Config, auth: splunk.Credentials, scope: Scope,
                 mapping: Mapping, sourcetypes: tuple[str, ...] = ()) -> Export:
    search = build_search(config, scope, mapping, sourcetypes)
    return _fetch_query(config, auth, scope, search)


def _fetch_query(config: splunk.Config, auth: splunk.Credentials,
                 scope: Scope, search: str) -> Export:
    splunk.validate_credentials(auth)
    form = {
        "search": search, "output_mode": "json", "preview": "false",
        "output_time_format": splunk.SPLUNK_OUTPUT_TIME_FORMAT,
        "earliest_time": _epoch(scope.start), "latest_time": _epoch(scope.end),
    }
    body = splunk._request(config, auth, "/services/search/v2/jobs/export", form)
    result = parse_export(body)
    return Export(result.results_jsonl, result.raw_export, result.rows,
                  result.complete, result.warnings, search)


def fetch_investigation(config: splunk.Config, auth: splunk.Credentials, scope: Scope,
                        mapping: Mapping, known_verification_ids: tuple[str, ...] = (),
                        sourcetypes: tuple[str, ...] = ()) -> Collection:
    """Fetch, preserve, and parse a bounded historical Splunk search."""
    export = fetch_export(config, auth, scope, mapping, sourcetypes)
    return _parse_fetched(export, scope, mapping, known_verification_ids)


def fetch_filtered(config: splunk.Config, auth: splunk.Credentials, scope: Scope,
                   mapping: Mapping, filters: InvestigationFilters,
                   known_verification_ids: tuple[str, ...] = (),
                   sourcetypes: tuple[str, ...] = ()) -> Collection:
    """Apply fixed literal pivots in Splunk and independently to returned events."""
    search = build_filtered_search(config, scope, mapping, filters, sourcetypes)
    collection = _parse_fetched(_fetch_query(config, auth, scope, search), scope,
                                mapping, known_verification_ids)
    collection.events = [event for event in collection.events if (
        (not filters.source_ip or event.source_ip == filters.source_ip)
        and (not filters.user or event.user == filters.user)
        and (not filters.session or event.session == filters.session)
        and (not filters.event_kind or event.event_kind.lower() == filters.event_kind.lower())
        and (not filters.path_contains or filters.path_contains in event.path)
    )]
    collection.stats.selected = len(collection.events)
    collection.stats.known_artex = sum(event.known_artex for event in collection.events)
    return collection


def _parse_fetched(export: Export, scope: Scope, mapping: Mapping,
                   known_verification_ids: tuple[str, ...]) -> Collection:
    mapped = splunk_mapping(mapping)
    collection = parse_files(
        [InputFile("splunk-events.jsonl", export.results_jsonl.decode("utf-8"))],
        scope, mapped, export.complete, False, known_verification_ids,
    )
    collection.source_kind = "splunk"
    collection.query = export.search
    collection.collected_at = datetime.now(UTC)
    collection.coverage_confirmed = export.complete
    collection.complete = collection.complete and export.complete
    replacements = {
        "파일의 출처·조회 범위는 업로더의 확인에 의존합니다. 원본 시스템의 검색 조건과 파일을 보관하세요.":
            "저장된 Splunk 연결에 생성된 검색식을 실행한 결과입니다. 조회 완료가 원본 로그의 보존 기간·수집기 범위까지 보증하지는 않습니다.",
        "조사 시간·대상의 전체 조회 결과를 빠짐없이 수집했다는 확인이 없습니다.":
            "Splunk 검색 응답의 전체 수집을 확인하지 못했습니다. 검색 진단·결과 한도를 확인하세요.",
    }
    collection.warnings = [replacements.get(warning, warning)
                           for warning in collection.warnings]
    collection.warnings.extend(export.warnings)
    if export.rows > MAX_ROWS:
        collection.stats.truncated += export.rows - MAX_ROWS
    collection.files.append(FileEvidence(
        "splunk-export.jsonl", hashlib.sha256(export.raw_export).hexdigest(),
        len(export.raw_export), export.rows, export.raw_export.decode("utf-8"),
    ))
    return collection


def _epoch(value: datetime) -> str:
    instant = value.astimezone(UTC)
    return f"{int(instant.timestamp())}.{instant.microsecond:06d}000"
