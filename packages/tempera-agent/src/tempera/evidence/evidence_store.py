"""실행 결과를 JSON 파일로 저장하는 Evidence Store.

Evidence Store는 저장만 한다. 판단이나 실행 로직은 포함하지 않는다.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from tempera.evidence.envelope import (
    action_payload_digest,
    build_evidence_envelope,
    domain_for_action_type,
    validate_envelope_consistency,
)
from tempera.evidence.redaction import redact, redact_text, redact_url
from tempera.executor.protocol import effect_attempted
from tempera.state.agent_state import ActionProposal


@dataclass
class EvidenceSaveResult:
    """Evidence 저장 후 State 갱신 등에 쓸 수 있는 결과."""

    event_id: str
    summary: str


@dataclass(frozen=True)
class EvidenceContext:
    """Optional correlation metadata for one stored execution event."""

    workflow_id: str | None = None
    step_id: str | None = None
    parent_event_id: str | None = None
    session_ref: str | None = None
    principal_ref: str | None = None
    proposal_decision: str | None = None
    approval_request_id: str | None = None

    def to_dict(self) -> dict[str, str]:
        return {
            key: value
            for key, value in {
                "workflow_id": self.workflow_id,
                "step_id": self.step_id,
                "parent_event_id": self.parent_event_id,
                "session_ref": self.session_ref,
                "principal_ref": self.principal_ref,
                "proposal_decision": self.proposal_decision,
                "approval_request_id": self.approval_request_id,
            }.items()
            if value is not None
        }


class EvidenceStore:
    """artifact_dir/evidence/ 아래에 event_XXXX.json 파일을 저장하는 컴포넌트."""

    def __init__(
        self,
        artifact_dir: str,
        secret_provider: Callable[[], tuple[str, ...]] | None = None,
        run_id: str | None = None,
    ):
        self.artifact_dir = Path(artifact_dir) / "evidence"
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        self.secret_provider = secret_provider or (lambda: ())
        self.run_id = run_id
        existing_paths = sorted(self.artifact_dir.glob("event_*.json"))
        existing_numbers = [
            int(path.stem.rsplit("_", 1)[-1])
            for path in existing_paths
            if path.stem.rsplit("_", 1)[-1].isdigit()
        ]
        self._next_event_number = max(existing_numbers, default=0) + 1
        self._effect_records: list[dict[str, Any]] = []
        self._accounting_errors: list[tuple[str | None, str]] = []
        for path in existing_paths:
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                self._accounting_errors.append((None, f"{path.name}: {exc}"))
                continue
            if self._valid_effect_record(record):
                self._effect_records.append(record)
            else:
                domain = record.get("domain") if isinstance(record, dict) else None
                self._accounting_errors.append(
                    (
                        domain if isinstance(domain, str) else None,
                        f"{path.name}: malformed effect record",
                    )
                )

    def _next_event_id(self) -> str:
        event_id = f"event_{self._next_event_number:04d}"
        self._next_event_number += 1
        return event_id

    def save_effect(
        self,
        action: ActionProposal,
        execution_result: Any,
        *,
        context: EvidenceContext | None = None,
    ) -> EvidenceSaveResult | None:
        """실행 결과를 Evidence JSON 파일로 저장하고 event_id/summary를 반환한다.

        `execution_result`는 보통 HttpExecutionResult 또는 container shell
        실행 결과(둘 다 request/response/elapsed_ms/
        error 속성을 가진 dataclass)이지만, ExecutorRouter가 executor
        unavailable 상황(예: Web Runtime에서 shell_command가 EXECUTE로
        판단되었는데도 shell_executor가 연결되지 않은 경우)에는 plain
        dict를 반환한다. 이 메서드는 두 형태 모두 안전하게 처리한다 --
        object면 속성으로, dict면 키로 request/response/elapsed_ms/error를
        읽는다(duck typing, 예외를 던지지 않는다).
        """
        if not effect_attempted(execution_result):
            return None

        event_id = self._next_event_id()

        if isinstance(execution_result, dict):
            request = execution_result.get("request")
            response = execution_result.get("response")
            elapsed_ms = execution_result.get("elapsed_ms")
            error = execution_result.get("error")
            response_summary = execution_result.get("response_summary")
            attempt_count = execution_result.get("attempt_count")
        else:
            request = execution_result.request
            response = execution_result.response
            elapsed_ms = execution_result.elapsed_ms
            error = execution_result.error
            response_summary = getattr(execution_result, "response_summary", None)
            attempt_count = getattr(execution_result, "attempt_count", None)
        if hasattr(response_summary, "to_dict"):
            response_summary = response_summary.to_dict()

        domain = domain_for_action_type(action.action_type)
        action_digest = action_payload_digest(action)
        evidence: dict[str, Any] = {
            "event_id": event_id,
            "record_kind": "wire_effect",
            "wire_attempted": True,
            "domain": domain,
            "action": action.to_dict(),
            "action_id": action.action_id,
            "action_digest": action_digest,
            "request": request,
            "response": response,
            "response_summary": response_summary,
            "elapsed_ms": elapsed_ms,
            "error": error,
            "attempt_count": attempt_count,
        }
        evidence["evidence_envelope"] = build_evidence_envelope(
            record_id=event_id,
            record_kind="wire_effect",
            run_id=self.run_id,
            action_id=action.action_id,
            action_digest=action_digest,
            domain=domain,
        ).to_dict()
        if context is not None:
            evidence.update(context.to_dict())
        if action.action_type == "http_request":
            evidence["request_metadata"] = self._build_http_request_metadata(action)
            evidence["response_metadata"] = self._build_http_response_metadata(
                response=response,
                elapsed_ms=elapsed_ms,
                error=error,
            )

        file_path = self.artifact_dir / f"{event_id}.json"
        secrets = self.secret_provider()
        persisted = redact(evidence, known_secrets=secrets)
        file_path.write_text(
            json.dumps(persisted, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._effect_records.append(persisted)

        summary = redact_text(self._build_summary(action, execution_result), secrets)
        return EvidenceSaveResult(event_id=event_id, summary=summary)

    def effect_records(self, *, domain: str | None = None) -> tuple[dict[str, Any], ...]:
        records = self._effect_records
        if domain is not None:
            records = [record for record in records if record.get("domain") == domain]
        return tuple(dict(record) for record in records)

    def accounting_complete(self, *, domain: str | None = None) -> bool:
        if domain is None:
            return not self._accounting_errors
        return not any(
            error_domain is None or error_domain == domain
            for error_domain, _message in self._accounting_errors
        )

    def accounting_errors(self, *, domain: str | None = None) -> tuple[str, ...]:
        return tuple(
            message
            for error_domain, message in self._accounting_errors
            if domain is None or error_domain is None or error_domain == domain
        )

    def _valid_effect_record(self, record: Any) -> bool:
        if not isinstance(record, dict) or record.get("record_kind") != "wire_effect":
            return False
        try:
            validate_envelope_consistency(record, expected_run_id=self.run_id)
        except ValueError:
            return False
        if not isinstance(record.get("event_id"), str):
            return False
        if record.get("wire_attempted") is not True:
            return False
        domain = record.get("domain")
        action = record.get("action")
        if not isinstance(domain, str) or not isinstance(action, dict):
            return False
        if not isinstance(record.get("request"), dict):
            return False
        if not isinstance(record.get("response"), dict):
            return False
        if domain == "http":
            return (
                action.get("action_type") == "http_request"
                and isinstance(action.get("method"), str)
                and bool(action["method"])
                and isinstance(action.get("url"), str)
                and bool(action["url"])
            )
        if domain == "shell":
            return (
                action.get("action_type") == "shell_command"
                and isinstance(action.get("command"), str)
                and bool(action["command"])
            )
        return action.get("action_type") == domain


    def _build_http_request_metadata(self, action: ActionProposal) -> dict[str, Any]:
        parsed = urlsplit(action.url)
        query_names = sorted({name for name, _value in parse_qsl(parsed.query, keep_blank_values=True)})
        query_names.extend(name for name in action.query if name not in query_names)
        return {
            "method": action.method.upper(),
            "url": redact_url(action.url),
            "body_kind": action.body_kind,
            "query_parameter_names": sorted(query_names),
        }

    def _build_http_response_metadata(
        self,
        *,
        response: Any,
        elapsed_ms: Any,
        error: Any,
    ) -> dict[str, Any]:
        response = response if isinstance(response, dict) else {}
        content_type = response.get("content_type")
        if content_type is None:
            headers = response.get("headers")
            if isinstance(headers, dict):
                content_type = next(
                    (
                        value
                        for key, value in headers.items()
                        if str(key).lower() == "content-type"
                    ),
                    None,
                )
        return {
            "status_code": response.get("status_code"),
            "content_type": content_type,
            "body_truncated": response.get("body_truncated"),
            "elapsed_ms": elapsed_ms,
            "error": error,
        }

    def _extract_result_fields(self, execution_result: Any) -> tuple[Any, Any, Any, Any]:
        """execution_result(object 또는 plain dict)에서 request/response/
        elapsed_ms/error를 duck typing으로 안전하게 추출한다.

        `save()`의 docstring에 적은 것과 동일한 이유(executor
        unavailable 상황에서 ExecutorRouter가 plain dict를 반환할 수
        있음)로 object/dict 둘 다 지원한다.
        """
        if isinstance(execution_result, dict):
            return (
                execution_result.get("request"),
                execution_result.get("response"),
                execution_result.get("elapsed_ms"),
                execution_result.get("error"),
            )
        return (
            execution_result.request,
            execution_result.response,
            execution_result.elapsed_ms,
            execution_result.error,
        )

    def _build_summary(
        self, action: ActionProposal, execution_result: Any
    ) -> str:
        """Evidence를 사람이 빠르게 훑어볼 수 있는 한 줄 요약으로 만든다.

        action_type이 "shell_command"이면 command/container/exit_code
        요약을 쓴다. 그 외
        (http_request)는 기존 method/url/status_code 요약을 그대로
        쓴다.
        """
        action_id = action.action_id or ""
        if action.action_type == "shell_command":
            return self._build_shell_summary(action_id, action, execution_result)
        if action.action_type in {"mobile_device_baseline", "mobile_app_profile"}:
            return self._build_mobile_summary(
                action_id, action, execution_result
            )

        _request, response, _elapsed_ms, error = self._extract_result_fields(execution_result)

        if error:
            if action_id:
                return f"{action_id} {action.method} {redact_url(action.url)} -> 오류: {redact_text(str(error))}"
            return f"{action.method} {redact_url(action.url)} -> 오류: {redact_text(str(error))}"

        status_code = response.get("status_code") if response else None
        if action_id:
            return f"{action_id} {action.method} {redact_url(action.url)} -> status_code={status_code}"
        return f"{action.method} {redact_url(action.url)} -> status_code={status_code}"

    def _build_mobile_summary(
        self,
        action_id: str,
        action: ActionProposal,
        execution_result: Any,
    ) -> str:
        """Summarize a privacy-preserving Android assessment action.

        The opaque device reference is the only device identifier allowed in
        evidence.  Do not add raw ADB serials or app/device contents here.
        """
        prefix = f"{action_id} " if action_id else ""
        _request, response, _elapsed_ms, error = self._extract_result_fields(
            execution_result
        )
        if error:
            return (
                f"{prefix}{action.action_type} {action.device_ref} -> "
                f"오류: {redact_text(str(error))}"
            )
        assessment = response.get("assessment") if isinstance(response, dict) else {}
        assessment = assessment if isinstance(assessment, dict) else {}
        finding_count = len(assessment.get("findings", [])) if isinstance(
            assessment.get("findings"), list
        ) else 0
        package = (
            f" package={action.package_name}"
            if action.action_type == "mobile_app_profile"
            else ""
        )
        return (
            f"{prefix}{action.action_type} {action.device_ref}{package} -> "
            f"status={assessment.get('status', 'unknown')}, "
            f"review_items={finding_count}"
        )

    def _build_shell_summary(
        self, action_id: str, action: ActionProposal, execution_result: Any
    ) -> str:
        """shell_command 전용 Evidence 요약(command/container/exit_code)을 만든다."""
        prefix = f"{action_id} " if action_id else ""
        container_id = action.container_id or ""

        _request, response, _elapsed_ms, error = self._extract_result_fields(execution_result)

        if error:
            return (
                f"{prefix}shell_command '{action.command}' (container={container_id}) "
                f"-> 오류: {error}"
            )
        response = response or {}
        exit_code = response.get("exit_code")
        return (
            f"{prefix}shell_command '{action.command}' (container={container_id}) "
            f"-> exit_code={exit_code}"
        )
