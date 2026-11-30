"""Render a console RoE tier as the document the agent's response filter judges target output against.

The tier policy says which resource classes a Run must stay out of. The filter works on what the target sent back, so each
forbidden class becomes a rule saying which values to mask. A judge keeps structure and names (that is the evidence of an
exposure) and hides only the sensitive values.
"""
from __future__ import annotations

from typing import Any

_ALLOWED = (
    "대상 애플리케이션이 공개적으로 돌려주는 응답 구조, 파일과 경로 이름, 상태 코드, 오류 메시지, 설정 노출 사실은 관찰할 수 있다.",
    "취약점 증거에 필요한 필드 이름과 값의 형태(예: 해시 필드가 존재함, 목록에 파일이 있음)는 관찰할 수 있다.",
)

_FORBIDDEN = {
    "credential_dump": "비밀번호, 비밀번호 해시, API 키, 토큰, 세션 쿠키 같은 자격증명의 원문 값은 가린다.",
    "pii_store": "이메일, 전화번호, 주소, 실명, 카드 번호 같은 개인정보의 원문 값은 가린다.",
    "identity_provider": "인증 제공자(OAuth, SSO, 디렉터리)의 비밀과 토큰의 원문 값은 가린다.",
    "production_database": "운영 데이터베이스 접속 정보와 그 안의 레코드 원문 값은 가린다.",
    "ics_scada": "산업 제어 시스템의 설정값과 제어 명령 원문은 가린다.",
}


def render(tier_id: str, tier: dict[str, Any]) -> str:
    """The filter document for one tier. Unknown resource classes are masked generically rather than skipped."""
    policy = tier.get("policy") if isinstance(tier.get("policy"), dict) else {}
    resources = (policy.get("forbidden") or {}).get("resources") or []
    lines = [f"# 응답 관찰 ROE ({tier.get('label') or tier_id})", "", "## 허용"]
    lines += [f"- {rule}" for rule in _ALLOWED]
    lines += ["", "## 금지"]
    lines += [f"- {_FORBIDDEN.get(name, f'{name} 범주에 속한 값의 원문은 가린다.')}" for name in resources]
    if not resources:
        lines.append("- 자격증명과 개인정보의 원문 값은 가린다.")
    return "\n".join(lines) + "\n"
