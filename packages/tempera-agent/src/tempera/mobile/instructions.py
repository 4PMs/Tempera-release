"""Translate a mobile assessment request into a small, safe check allow-list.

This module deliberately produces check identifiers, never ADB command text.
An LLM may later propose identifiers through ``validate_proposed_checks``;
the Runner still accepts only this fixed set before it touches a device.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable, Literal


MobileCheck = Literal[
    "backup_config",
    "debuggable",
    "exported_components",
    "permissions",
    "target_sdk",
    "static_code",
    "runtime_state",
]

ALL_MOBILE_CHECKS: tuple[MobileCheck, ...] = (
    "backup_config",
    "debuggable",
    "exported_components",
    "permissions",
    "target_sdk",
    "static_code",
    "runtime_state",
)

_KEYWORDS: tuple[tuple[MobileCheck, tuple[str, ...]], ...] = (
    ("backup_config", ("backup", "백업", "allowbackup")),
    ("debuggable", ("debug", "디버그", "디버깅")),
    ("exported_components", ("exported", "component", "컴포넌트", "외부 노출", "노출된")),
    ("permissions", ("permission", "권한")),
    ("target_sdk", ("target sdk", "sdk", "api level", "api 수준", "대상 sdk")),
    ("static_code", ("code", "코드", "정적", "root", "tamper", "secret", "시크릿", "취약점")),
    ("runtime_state", ("실행", "런타임", "동적", "동작", "runtime", "dynamic", "launch")),
)
_BROAD_REQUEST_TERMS = ("취약점", "보안", "점검", "진단", "security", "vulnerab", "assess", "profile")
# A read-only profile must refuse a request to alter the app or device even if
# that sentence also says "security" or another broad assessment word.
_MUTATING_REQUEST_TERMS = (
    "수정", "변경", "삭제", "설치", "제거", "초기화", "우회",
    "modify", "change", "delete", "install", "uninstall", "reset", "bypass",
)


@dataclass(frozen=True)
class MobileInstructionPlan:
    checks: tuple[MobileCheck, ...]
    source: Literal["deterministic", "validated_proposal", "default"]
    clarification_required: bool = False

    def to_dict(self) -> dict:
        return {**asdict(self), "checks": list(self.checks)}


def plan_mobile_instruction(instruction: str | None) -> MobileInstructionPlan:
    """Use deterministic matching first, so common requests need no LLM call."""
    if not isinstance(instruction, str) or not instruction.strip():
        return MobileInstructionPlan(ALL_MOBILE_CHECKS, "default")
    normalized = instruction.casefold()
    if any(term in normalized for term in _MUTATING_REQUEST_TERMS):
        return MobileInstructionPlan((), "deterministic", clarification_required=True)
    selected = tuple(check for check, terms in _KEYWORDS if any(term in normalized for term in terms))
    if selected:
        return MobileInstructionPlan(selected, "deterministic")
    if any(term in normalized for term in _BROAD_REQUEST_TERMS):
        return MobileInstructionPlan(ALL_MOBILE_CHECKS, "deterministic")
    return MobileInstructionPlan((), "deterministic", clarification_required=True)


def validate_proposed_checks(proposed: Iterable[object]) -> MobileInstructionPlan:
    """Validate a future LLM/Strategy proposal before it can reach the adapter."""
    selected: list[MobileCheck] = []
    for value in proposed:
        if value not in ALL_MOBILE_CHECKS:
            raise ValueError("mobile instruction proposed an unsupported check")
        if value not in selected:
            selected.append(value)
    if not selected:
        raise ValueError("mobile instruction must propose at least one check")
    return MobileInstructionPlan(tuple(selected), "validated_proposal")
