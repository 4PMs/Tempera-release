"""Persist one bounded, offline historical investigation as a Tempera task."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from tempera.db.tasks import TaskStore
from tempera_defense.investigation import (
    MAX_UPLOAD_BYTES,
    InputFile,
    Mapping,
    Scope,
    validate_mapping,
    validate_scope,
)
from tempera_defense.investigation_analysis import analyze, build_defensive_plan
from tempera_defense.investigation_parse import parse_files
from tempera_defense.securitysource import investigation as splunk_investigation
from tempera_defense.securitysource import splunk

KIND = "defense_investigation"
_DATABASE = "defense-investigation.sqlite3"
_GOAL = "Analyze historical events within the selected asset and time scope"


def _datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("조사 시작·종료 시각에는 시간대가 필요합니다")
        return value
    if not isinstance(value, str):
        raise TypeError("조사 시작·종료 시각은 RFC 3339 형식이어야 합니다")
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("조사 시작·종료 시각은 RFC 3339 형식이어야 합니다") from exc
    if result.tzinfo is None:
        raise ValueError("조사 시작·종료 시각에는 시간대가 필요합니다")
    return result


@dataclass(frozen=True)
class DefenseInvestigation:
    workspace: Path
    collection: dict
    analysis: dict
    sources: tuple[dict, ...]

    @classmethod
    def load(cls, config_path: Path, config: dict) -> DefenseInvestigation | SplunkDefenseInvestigation:
        allowed = {"kind", "workspace", "scope", "mapping", "files",
                   "coverage_confirmed", "target_scope_confirmed",
                   "known_verification_ids", "splunk", "sourcetypes"}
        if config.get("kind") != KIND or set(config) - allowed:
            raise ValueError("침해 조사 설정이 올바르지 않습니다")
        base = config_path.resolve().parent
        workspace = config.get("workspace")
        if not isinstance(workspace, str) or not workspace.strip():
            raise ValueError("작업공간 경로를 입력해야 합니다")
        scope_data = config.get("scope")
        if not isinstance(scope_data, dict) or set(scope_data) != {
                "target", "path_prefix", "start", "end"}:
            raise ValueError("조사 범위에는 대상·경로·시작·종료 시각이 필요합니다")
        scope = Scope(scope_data["target"], scope_data["path_prefix"],
                      _datetime(scope_data["start"]), _datetime(scope_data["end"]))
        validate_scope(scope)
        mapping_data = config.get("mapping", {})
        if not isinstance(mapping_data, dict) or set(mapping_data) - set(Mapping.__dataclass_fields__):
            raise ValueError("필드 매핑에 알 수 없는 항목이 있습니다")
        if any(not isinstance(value, str) for value in mapping_data.values()):
            raise ValueError("필드 매핑 값은 문자열이어야 합니다")
        mapping = Mapping(**mapping_data)
        validate_mapping(mapping)
        markers = config.get("known_verification_ids", [])
        if not isinstance(markers, list) or any(not isinstance(item, str) for item in markers):
            raise ValueError("알려진 검증 ID는 문자열 목록이어야 합니다")
        if "splunk" in config:
            if "files" in config or "coverage_confirmed" in config or "target_scope_confirmed" in config:
                raise ValueError("Splunk 조사는 설정된 검색을 사용하므로 로컬 파일을 함께 지정할 수 없습니다")
            return SplunkDefenseInvestigation.load(
                base / workspace, scope, mapping, tuple(markers), config,
            )
        for name in ("coverage_confirmed", "target_scope_confirmed"):
            if not isinstance(config.get(name), bool):
                raise TypeError(f"{name}은 명시적인 참·거짓 값이어야 합니다")
        paths = config.get("files")
        if not isinstance(paths, list) or not 1 <= len(paths) <= 20 or any(
                not isinstance(item, str) or not item.strip() for item in paths):
            raise ValueError("로컬 파일은 1~20개 경로로 지정해야 합니다")
        files: list[InputFile] = []
        sources: list[dict] = []
        total = 0
        for path in paths:
            candidate = base / path
            if not candidate.is_file():
                raise ValueError(f"조사 파일이 없습니다: {path}")
            with candidate.open("rb") as handle:
                content = handle.read(MAX_UPLOAD_BYTES - total + 1)
            total += len(content)
            if total > MAX_UPLOAD_BYTES:
                raise ValueError("파일 원문 합계는 8 MiB 이하여야 합니다")
            try:
                text = content.decode("utf-8")
            except UnicodeError as exc:
                raise ValueError(f"조사 파일은 UTF-8이어야 합니다: {path}") from exc
            files.append(InputFile(candidate.name, text))
            sources.append({"name": candidate.name, "sha256": hashlib.sha256(content).hexdigest(),
                            "byte_length": len(content)})
        collection = parse_files(files, scope, mapping, config["coverage_confirmed"],
                                 config["target_scope_confirmed"], markers)
        analysis = analyze(build_defensive_plan(), scope, collection)
        return cls(base / workspace, asdict(collection), asdict(analysis), tuple(sources))

    def summary(self) -> dict:
        return {"kind": KIND, "workspace": str(self.workspace),
                "target": self.collection["scope"]["target"], "sources": self.sources,
                "selected": self.collection["stats"]["selected"],
                "complete": self.collection["complete"]}

    def run(self) -> dict:
        return _persist(self.workspace, self.collection, self.analysis, self.sources)


@dataclass(frozen=True)
class SplunkDefenseInvestigation:
    workspace: Path
    scope: Scope
    mapping: Mapping
    config: splunk.Config
    token_env: str
    sourcetypes: tuple[str, ...]
    known_verification_ids: tuple[str, ...]
    search: str

    @classmethod
    def load(cls, workspace: Path, scope: Scope, mapping: Mapping,
             markers: tuple[str, ...], data: dict) -> SplunkDefenseInvestigation:
        settings = data["splunk"]
        if not isinstance(settings, dict) or set(settings) != {
                "base_url", "streams", "correlation_field", "action_field", "token_env"} and set(settings) != {
                    "base_url", "streams", "correlation_field", "action_field", "token_env",
                    "tls_fingerprint"}:
            raise ValueError("Splunk에는 base_url·streams·correlation_field·action_field·token_env가 필요합니다")
        streams_data = settings["streams"]
        if not isinstance(streams_data, list) or any(
                not isinstance(item, dict) or set(item) != {"index", "sourcetype", "kind"}
                for item in streams_data):
            raise ValueError("Splunk 로그 스트림에는 index·sourcetype·kind가 필요합니다")
        for name in ("base_url", "correlation_field", "action_field", "token_env"):
            if not isinstance(settings[name], str):
                raise TypeError(f"Splunk {name}은 문자열이어야 합니다")
        if "tls_fingerprint" in settings and not isinstance(settings["tls_fingerprint"], str):
            raise TypeError("Splunk tls_fingerprint는 문자열이어야 합니다")
        if any(not all(isinstance(value, str) for value in item.values())
               for item in streams_data):
            raise TypeError("Splunk 로그 스트림 항목은 문자열이어야 합니다")
        if not settings["token_env"].isidentifier():
            raise ValueError("Splunk token_env는 환경 변수 이름이어야 합니다")
        config = splunk.validate(splunk.Config(
            base_url=settings["base_url"],
            streams=tuple(splunk.LogStream(**item) for item in streams_data),
            correlation_field=settings["correlation_field"],
            action_field=settings["action_field"],
            tls_fingerprint=settings.get("tls_fingerprint", ""),
        ))
        sourcetypes = data.get("sourcetypes", [])
        if not isinstance(sourcetypes, list) or any(
                not isinstance(item, str) for item in sourcetypes):
            raise ValueError("sourcetypes는 문자열 목록이어야 합니다")
        search = splunk_investigation.build_search(config, scope, mapping,
                                                    tuple(sourcetypes))
        return cls(workspace, scope, mapping, config, settings["token_env"],
                   tuple(sourcetypes), markers, search)

    def summary(self) -> dict:
        return {"kind": KIND, "workspace": str(self.workspace),
                "target": self.scope.target, "source_kind": "splunk",
                "search": self.search}

    def run(self) -> dict:
        token = os.environ.get(self.token_env, "")
        if not token:
            raise ValueError(f"Splunk 토큰 환경 변수가 설정되지 않았습니다: {self.token_env}")
        collection = splunk_investigation.fetch_investigation(
            self.config, splunk.Credentials(token=token), self.scope, self.mapping,
            self.known_verification_ids, self.sourcetypes,
        )
        analysis = analyze(build_defensive_plan(), self.scope, collection)
        sources = tuple({"name": item.name, "sha256": item.sha256,
                         "byte_length": item.bytes} for item in collection.files)
        return _persist(self.workspace, asdict(collection), asdict(analysis), sources)


def _persist(workspace: Path, collection: dict, analysis: dict,
             sources: tuple[dict, ...]) -> dict:
    workspace.mkdir(parents=True, exist_ok=True)
    store = TaskStore(workspace / _DATABASE)
    key = hashlib.sha256(json.dumps(
        [KIND, collection["scope"], collection["mapping"], sources,
         collection["coverage_confirmed"], collection["target_scope_confirmed"],
         collection.get("query", ""), analysis],
        ensure_ascii=False, sort_keys=True, default=str,
    ).encode()).hexdigest()
    with store._connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS defense_investigations (
            input_key TEXT PRIMARY KEY,
            task_id INTEGER NOT NULL UNIQUE REFERENCES tasks(id),
            result_json TEXT NOT NULL
        )""")
        previous = db.execute("SELECT result_json FROM defense_investigations WHERE input_key=?",
                              (key,)).fetchone()
        if previous is not None:
            return json.loads(previous["result_json"])
        task = store._create(db, "Historical defensive investigation", _GOAL, ())
        exploration = store._task(db, task)["exploration_id"]
        root = store._origin(db, exploration)
        goal = store._node(db, exploration, "goal", "open", _GOAL, "system")
        intent = store._node(db, exploration, "intent", "done", _GOAL, "operator")
        fact = store._node(db, exploration, "fact", "confirmed",
                           analysis["summary"], "worker")
        db.executemany("INSERT INTO edges VALUES(?,?,?)", (
            (root, "spawns", goal), (root, "derived_from", intent),
            (intent, "yields", fact),
        ))
        db.execute("UPDATE nodes SET owner='investigation',completed_at=CURRENT_TIMESTAMP WHERE id=?",
                   (intent,))
        store._mark_goal_met(db, task, goal, fact)
        db.execute("UPDATE tasks SET admitted=1,bootstrapped=1 WHERE id=?", (task,))
        store._terminal(db, task, "done")
        record = {"kind": KIND, "task_id": task, "status": "done",
                  "plan": asdict(build_defensive_plan()),
                  "sources": sources, "collection": collection,
                  "analysis": analysis}
        db.execute("INSERT INTO defense_investigations VALUES(?,?,?)", (
            key, task, json.dumps(record, ensure_ascii=False, default=str),
        ))
        return record


def show_investigation(workspace: Path, task_id: int) -> dict:
    if task_id < 1 or task_id >= 2**63:
        raise ValueError("양의 task ID가 필요합니다")
    database = workspace / _DATABASE
    if not database.is_file():
        raise ValueError("이 작업공간에 침해 조사 데이터베이스가 없습니다")
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
        row = db.execute("SELECT result_json FROM defense_investigations WHERE task_id=?",
                         (task_id,)).fetchone()
    if row is None:
        raise ValueError("알 수 없는 침해 조사 task입니다")
    return json.loads(row[0])
