"""Contracts for the first, read-only Android mobile assessment.

These contracts intentionally do not contain arbitrary commands, account
identifiers, package inventories, screenshots, or application data.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
from typing import Literal

_PACKAGE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")


def device_reference(serial: str) -> str:
    """Return a stable opaque reference without persisting the raw ADB serial."""
    if not isinstance(serial, str) or not serial.strip():
        raise ValueError("ADB serial is required")
    return f"android-{sha256(serial.strip().encode('utf-8')).hexdigest()[:16]}"


@dataclass(frozen=True)
class MobileDeviceRef:
    """The Console-safe identity for an enrolled Android device."""

    reference: str
    platform: Literal["android"] = "android"

    @classmethod
    def from_serial(cls, serial: str) -> MobileDeviceRef:
        return cls(reference=device_reference(serial))


@dataclass(frozen=True)
class MobileAssessmentPolicy:
    """An explicit privacy boundary for one locally connected lab device."""

    device_serial: str
    approved_packages: tuple[str, ...] = ()
    max_security_patch_age_days: int | None = 365
    allow_screenshot: bool = False
    allow_app_log: bool = False
    allow_apk_install: bool = False
    allow_runtime_observation: bool = False

    def __post_init__(self) -> None:
        if not self.device_serial.strip():
            raise ValueError("device_serial is required")
        if self.max_security_patch_age_days is not None and self.max_security_patch_age_days < 1:
            raise ValueError("max_security_patch_age_days must be positive or None")
        if any(not isinstance(package, str) or not _PACKAGE_NAME.fullmatch(package) for package in self.approved_packages):
            raise ValueError("approved_packages must contain valid Android package names")

    @property
    def device(self) -> MobileDeviceRef:
        return MobileDeviceRef.from_serial(self.device_serial)


@dataclass(frozen=True)
class MobileDeviceBaseline:
    """The small device posture set allowed by the MVP privacy policy."""

    device: MobileDeviceRef
    manufacturer: str
    model: str
    android_release: str
    sdk_level: str
    security_patch: str
    verified_boot_state: str

    def as_evidence(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class MobileFinding:
    id: str
    title: str
    status: Literal["review_required", "informational"]
    rationale: str


@dataclass(frozen=True)
class MobileStaticSignal:
    """A code-level signal with no raw APK strings or source attached."""

    id: str
    category: str
    summary: str
    evidence_count: int


@dataclass(frozen=True)
class MobileRuntimeObservation:
    """Minimal app-lifecycle evidence; it contains neither screen nor app data."""

    package_name: str
    launch_requested: bool
    foreground_observed: bool | None
    status: Literal["observed", "not_approved", "failed"]


@dataclass(frozen=True)
class MobileScreenCapture:
    """A Console-safe reference to one approved emulator screenshot.

    No image bytes, device serial, OCR text, or screen coordinates are put in
    the Run result.  The local Console resolves ``capture_id`` to a PNG below
    that Run's private evidence directory.
    """

    capture_id: str
    phase: Literal["app_foreground"]
    status: Literal["captured", "unavailable", "blocked"]
    sha256: str | None = None


@dataclass(frozen=True)
class MobileApplicationProfile:
    """Read-only manifest profile of one customer-approved APK."""

    device: MobileDeviceRef
    package_name: str
    version_name: str | None
    min_sdk: int | None
    target_sdk: int | None
    allow_backup: bool | None
    debuggable: bool | None
    exported_components: tuple[str, ...]
    requested_permissions: tuple[str, ...]
    apk_sha256: str


@dataclass(frozen=True)
class MobileAssessmentResult:
    status: Literal["completed", "blocked", "failed"]
    baseline: MobileDeviceBaseline | None = None
    application: MobileApplicationProfile | None = None
    findings: tuple[MobileFinding, ...] = ()
    static_signals: tuple[MobileStaticSignal, ...] = ()
    runtime_observation: MobileRuntimeObservation | None = None
    screen_captures: tuple[MobileScreenCapture, ...] = ()
    evidence_kinds: tuple[str, ...] = ("mobile_device_baseline",)
    error: str | None = None

    def to_dict(self) -> dict:
        data = asdict(self)
        # Dataclass conversion keeps tuples as tuples; JSON callers need lists.
        data["findings"] = [asdict(item) for item in self.findings]
        data["static_signals"] = [asdict(item) for item in self.static_signals]
        data["evidence_kinds"] = list(self.evidence_kinds)
        data["screen_captures"] = [asdict(item) for item in self.screen_captures]
        return data


def patch_age_days(value: str, *, today: date) -> int | None:
    """Parse an Android security patch date without guessing missing values."""
    try:
        return max(0, (today - date.fromisoformat(value)).days)
    except (TypeError, ValueError):
        return None
