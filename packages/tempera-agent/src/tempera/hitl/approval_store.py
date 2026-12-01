"""HITL Approval Store(프로젝트 지정 용어).

승인 요청(`ApprovalRequest`)과 결정(`DecisionRecord`)을
`artifacts/runs/<run_id>/approvals/` 아래에 저장하는 전용 저장소다.

Evidence Store(`tempera/evidence/evidence_store.py`)와 절대 섞지
않는다 — Evidence는 "실제 요청/응답"이고, Approval은 "사람이 실행을
허용/거절했다는 감사(audit) 기록"이다. 두 저장소는 서로 다른
디렉터리에, 서로 다른 파일명 규칙으로 저장된다.

이 모듈은 저장만 한다. 승인 여부를 판단하지 않는다(그건
`tempera/hitl/approval_workflow.py`의 `ApprovalWorkflow`가 한다).
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from tempera.decision.models import DecisionRecord
from tempera.evidence.redaction import redact
from tempera.hitl.approval_workflow import ApprovalRequest


class ApprovalStore:
    """artifact_dir/approvals/ 아래에 승인 요청/결정 JSON을 저장하는 컴포넌트."""

    def __init__(
        self,
        artifact_dir: str,
        secret_provider: Callable[[], tuple[str, ...]] | None = None,
    ):
        self.artifact_dir = Path(artifact_dir) / "approvals"
        self.artifact_dir.mkdir(parents=True, exist_ok=True)
        self._secret_provider = secret_provider or (lambda: ())

    def save_request(self, request: ApprovalRequest) -> Path:
        """ApprovalRequest를 `approval_request_<NNNN>.json`으로 저장한다.

        파일명의 순번은 `request.request_id`(예: `approval_0001`)에서
        가져온다 — 별도의 카운터를 유지하지 않고 request_id와 파일명이
        항상 대응하도록 한다.
        """
        suffix = request.request_id.split("_", 1)[-1] if "_" in request.request_id else "0000"
        file_path = self.artifact_dir / f"approval_request_{suffix}.json"
        file_path.write_text(
            json.dumps(
                redact(request.to_dict(), known_secrets=self._secret_provider()),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return file_path

    def save_decision(self, decision: DecisionRecord) -> Path:
        """Approval DecisionRecord를 `approval_decision_<NNNN>.json`으로 저장한다."""
        suffix = (
            decision.request_id.split("_", 1)[-1] if "_" in decision.request_id else "0000"
        )
        file_path = self.artifact_dir / f"approval_decision_{suffix}.json"
        file_path.write_text(
            json.dumps(
                redact(decision.to_dict(), known_secrets=self._secret_provider()),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return file_path
