"""Common typed envelope for planner-proposed actions."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar

from tempera.state.http_action import HttpActionPayload


@dataclass
class ShellCommandPayload:
    command: str
    container_id: str = ""

    def validate(self) -> None:
        if not isinstance(self.command, str) or not self.command:
            raise ValueError("shell_command payload의 command는 비어 있으면 안 됩니다.")
        if not isinstance(self.container_id, str):
            raise TypeError("shell_command payload의 container_id는 문자열이어야 합니다.")

    def to_dict(self) -> dict[str, Any]:
        return {"command": self.command, "container_id": self.container_id}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShellCommandPayload:
        _reject_unknown_payload_fields(data, {"command", "container_id"})
        if "command" not in data:
            raise ValueError("shell_command payload에 command가 필요합니다.")
        payload = cls(command=data["command"], container_id=data.get("container_id", ""))
        payload.validate()
        return payload


@dataclass
class FileWritePayload:
    path: str
    content: str = ""

    def validate(self) -> None:
        if not isinstance(self.path, str) or not self.path:
            raise ValueError("file_write payload의 path는 비어 있으면 안 됩니다.")
        if not isinstance(self.content, str):
            raise TypeError("file_write payload의 content는 문자열이어야 합니다.")

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "content": self.content}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FileWritePayload:
        _reject_unknown_payload_fields(data, {"path", "content"})
        if "path" not in data:
            raise ValueError("file_write payload에 path가 필요합니다.")
        payload = cls(path=data["path"], content=data.get("content", ""))
        payload.validate()
        return payload


@dataclass
class MobileDeviceBaselinePayload:
    """Opaque enrolled-device reference for a minimal Android posture check.

    This deliberately cannot carry a raw ADB serial, package name, shell
    command, file path, or capture request.  The local connector resolves the
    opaque reference to its private enrollment policy.
    """

    device_ref: str

    def validate(self) -> None:
        if not isinstance(self.device_ref, str) or not self.device_ref.startswith("android-"):
            raise ValueError("mobile_device_baseline payload requires an android-* device_ref")

    def to_dict(self) -> dict[str, Any]:
        return {"device_ref": self.device_ref}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MobileDeviceBaselinePayload:
        _reject_unknown_payload_fields(data, {"device_ref"})
        if "device_ref" not in data:
            raise ValueError("mobile_device_baseline payload requires device_ref")
        payload = cls(device_ref=data["device_ref"])
        payload.validate()
        return payload


@dataclass
class MobileApplicationProfilePayload:
    """An opaque device reference plus exactly one approved Android package."""

    device_ref: str
    package_name: str

    def validate(self) -> None:
        if not isinstance(self.device_ref, str) or not self.device_ref.startswith("android-"):
            raise ValueError("mobile_app_profile payload requires an android-* device_ref")
        if not isinstance(self.package_name, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", self.package_name
        ):
            raise ValueError("mobile_app_profile payload requires a valid Android package name")

    def to_dict(self) -> dict[str, Any]:
        return {"device_ref": self.device_ref, "package_name": self.package_name}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MobileApplicationProfilePayload:
        _reject_unknown_payload_fields(data, {"device_ref", "package_name"})
        if "device_ref" not in data or "package_name" not in data:
            raise ValueError("mobile_app_profile payload requires device_ref and package_name")
        payload = cls(device_ref=data["device_ref"], package_name=data["package_name"])
        payload.validate()
        return payload


@dataclass
class KaliToolPayload:
    """Kali 컨테이너 안에서 단일 보안 도구를 실행하는 payload.

    tool은 허용된 도구 이름, args는 공백 구분 인자 문자열, container_id는
    실행 대상 Kali Docker container id다.
    """

    tool: str
    args: str = ""
    container_id: str = ""

    def validate(self) -> None:
        if not isinstance(self.tool, str) or not self.tool:
            raise ValueError("kali_tool payload의 tool은 비어 있으면 안 됩니다.")
        if not isinstance(self.args, str):
            raise TypeError("kali_tool payload의 args는 문자열이어야 합니다.")
        if not isinstance(self.container_id, str):
            raise TypeError("kali_tool payload의 container_id는 문자열이어야 합니다.")

    def to_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": self.args, "container_id": self.container_id}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> KaliToolPayload:
        _reject_unknown_payload_fields(data, {"tool", "args", "container_id"})
        if "tool" not in data:
            raise ValueError("kali_tool payload에 tool이 필요합니다.")
        payload = cls(
            tool=data["tool"],
            args=data.get("args", ""),
            container_id=data.get("container_id", ""),
        )
        payload.validate()
        return payload


ActionPayload = (
    HttpActionPayload
    | ShellCommandPayload
    | FileWritePayload
    | MobileDeviceBaselinePayload
    | MobileApplicationProfilePayload
    | KaliToolPayload
)

_PAYLOAD_TYPES: dict[str, type[ActionPayload]] = {
    "http_request": HttpActionPayload,
    "shell_command": ShellCommandPayload,
    "file_write": FileWritePayload,
    "mobile_device_baseline": MobileDeviceBaselinePayload,
    "mobile_app_profile": MobileApplicationProfilePayload,
    "kali_tool": KaliToolPayload,
}


def _reject_unknown_payload_fields(data: dict[str, Any], allowed: set[str]) -> None:
    if not isinstance(data, dict):
        raise TypeError("payload는 mapping이어야 합니다.")
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"지원하지 않는 payload field가 있습니다: {sorted(unknown)}")


@dataclass
class ActionEnvelope:
    """Action-type-independent metadata plus one strictly typed payload."""

    action_id: str | None
    action_type: str
    reason: str
    risk: str
    may_modify_state: bool
    payload: ActionPayload

    ALLOWED_RISKS: ClassVar[tuple[str, ...]] = ("low", "medium", "high")
    _FIELDS: ClassVar[frozenset[str]] = frozenset(
        {"action_id", "action_type", "reason", "risk", "may_modify_state", "payload"}
    )

    def validate(self) -> None:
        expected_payload_type = _PAYLOAD_TYPES.get(self.action_type)
        if expected_payload_type is None:
            raise ValueError(f"허용되지 않은 action_type입니다: {self.action_type!r}")
        if not isinstance(self.payload, expected_payload_type):
            raise ValueError(  # noqa: TRY004 - envelope validation uses ValueError.
                f"action_type {self.action_type!r}와 payload 타입이 일치하지 않습니다."
            )
        if not isinstance(self.reason, str) or not self.reason:
            raise ValueError("reason은 비어 있으면 안 됩니다.")
        if self.risk not in self.ALLOWED_RISKS:
            raise ValueError(f"허용되지 않은 risk 값입니다: {self.risk!r}")
        if not isinstance(self.may_modify_state, bool):
            raise TypeError("may_modify_state는 bool이어야 합니다.")
        if self.action_id is not None and (
            not isinstance(self.action_id, str) or not self.action_id
        ):
            raise ValueError("action_id는 비어 있지 않은 문자열 또는 None이어야 합니다.")
        self.payload.validate()

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_id": self.action_id,
            "action_type": self.action_type,
            "reason": self.reason,
            "risk": self.risk,
            "may_modify_state": self.may_modify_state,
            "payload": self.payload.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActionEnvelope:
        if not isinstance(data, dict):
            raise TypeError("ActionEnvelope는 mapping이어야 합니다.")
        unknown = set(data) - cls._FIELDS
        if unknown:
            raise ValueError(f"지원하지 않는 ActionEnvelope field가 있습니다: {sorted(unknown)}")
        missing = [
            field_name
            for field_name in cls._FIELDS
            if field_name not in data
        ]
        if missing:
            raise ValueError(f"ActionEnvelope에 필요한 필드가 누락되었습니다: {sorted(missing)}")
        action_type = data["action_type"]
        payload_type = _PAYLOAD_TYPES.get(action_type)
        if payload_type is None:
            raise ValueError(f"허용되지 않은 action_type입니다: {action_type!r}")
        payload = payload_type.from_dict(data["payload"])
        envelope = cls(
            action_id=data["action_id"],
            action_type=action_type,
            reason=data["reason"],
            risk=str(data["risk"]).lower(),
            may_modify_state=data["may_modify_state"],
            payload=payload,
        )
        envelope.validate()
        return envelope
