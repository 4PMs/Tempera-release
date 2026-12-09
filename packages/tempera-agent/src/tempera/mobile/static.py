"""Bounded, read-only static APK analysis for the mobile adapter.

The analyzer returns categories and counts only.  It never returns APK strings,
source code, secrets, or application data to the Console.  Those values may be
useful clues locally, but exporting them would turn a passive assessment into a
data-collection feature.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .contracts import MobileStaticSignal


class StaticAnalysisError(RuntimeError):
    """The approved APK could not be inspected as a ZIP/APK archive."""


class StaticApkAnalyzer:
    """Classify a small, privacy-preserving set of code-level security signals."""

    _MAX_DEX_BYTES = 16 * 1024 * 1024
    _PRINTABLE = re.compile(rb"[\x20-\x7e]{5,}")
    _SIGNALS: tuple[tuple[str, str, tuple[re.Pattern[str], ...]], ...] = (
        (
            "root_tamper_detection",
            "APK code contains root or tampering detection indicators.",
            (re.compile(r"root(?:ed|beer| detection)?", re.I), re.compile(r"magisk|busybox|test-keys|superuser", re.I)),
        ),
        (
            "debug_detection",
            "APK code contains debugger or instrumentation detection indicators.",
            (re.compile(r"debugger|frida|xposed|isdebuggable", re.I),),
        ),
        (
            "secret_handling",
            "APK code contains secret or verification-handling indicators.",
            (re.compile(r"secret|codecheck|verify\w*|congratulations", re.I),),
        ),
    )

    def inspect(self, apk_path: str | Path) -> tuple[MobileStaticSignal, ...]:
        """Inspect DEX and native-library presence without exposing their contents."""
        try:
            with zipfile.ZipFile(apk_path) as archive:
                dex_members = tuple(
                    item for item in archive.infolist()
                    if re.fullmatch(r"classes(?:\d+)?\.dex", Path(item.filename).name)
                )
                text = "\n".join(self._strings(archive.read(item)[: self._MAX_DEX_BYTES]) for item in dex_members)
                native_count = sum(1 for item in archive.infolist() if item.filename.startswith("lib/") and item.filename.endswith(".so"))
        except (OSError, zipfile.BadZipFile) as exc:
            raise StaticAnalysisError("approved APK static analysis could not read the APK archive") from exc

        signals: list[MobileStaticSignal] = []
        for signal_id, summary, patterns in self._SIGNALS:
            matches = sum(len(pattern.findall(text)) for pattern in patterns)
            if matches:
                signals.append(MobileStaticSignal(
                    id=f"mobile-static-{signal_id}",
                    category=signal_id,
                    summary=summary,
                    evidence_count=matches,
                ))
        if native_count:
            signals.append(MobileStaticSignal(
                id="mobile-static-native-code",
                category="native_code",
                summary="APK packages native Android libraries; native code review may be required.",
                evidence_count=native_count,
            ))
        return tuple(signals)

    @classmethod
    def _strings(cls, content: bytes) -> str:
        # DEX stores modified UTF-8 strings in a binary container.  Extracting
        # printable runs is sufficient for coarse signal classification; it is
        # intentionally not a decompiler and never exposes those runs.
        return "\n".join(match.group().decode("ascii", "ignore") for match in cls._PRINTABLE.finditer(content))
