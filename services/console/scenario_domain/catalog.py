from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any


# The console only exposes the two OWASP test catalogs in scope for this deployment.
VISIBLE_FRAMEWORKS = frozenset({"wstg", "mastg"})


CSV_FIELDS = [
    ("id", "항목 ID"),
    ("framework_label", "프레임워크"),
    ("category", "분류"),
    ("scope", "영역/플랫폼"),
    ("title", "진단 항목"),
    ("severity", "중요도"),
    ("method", "진단 방법"),
    ("criterion", "적합 기준"),
    ("porosity", "Porosity 유형"),
    ("osstmm_control", "OSSTMM 통제"),
    ("osstmm_limitation", "OSSTMM 한계"),
    ("source_url", "출처 URL"),
]

class ControlCatalog:
    """Read-only control definitions generated from the financial checklist workbook."""

    def __init__(self, path: Path):
        self.path = path
        self._frameworks: list[dict[str, Any]] = []
        self._controls: list[dict[str, Any]] = []
        self._by_id: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        if not self.path.exists():
            self._frameworks = []
            self._controls = []
            self._by_id = {}
            return
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self._frameworks = [item for item in payload.get("frameworks", []) if item.get("key") in VISIBLE_FRAMEWORKS]
        self._controls = [item for item in payload.get("controls", []) if item.get("framework") in VISIBLE_FRAMEWORKS]
        self._by_id = {control["id"]: control for control in self._controls}

    def frameworks(self) -> list[dict[str, Any]]:
        return [{**framework, "linked": 0} for framework in self._frameworks]

    def controls(self) -> list[dict[str, Any]]:
        summary_fields = ("id", "framework", "category", "scope", "title", "severity", "source_url")
        return [{field: control.get(field) for field in summary_fields} for control in self._controls]

    def get(self, control_id: str) -> dict[str, Any] | None:
        control = self._by_id.get(control_id)
        return dict(control) if control else None

    def csv_bytes(self) -> bytes:
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=[label for _, label in CSV_FIELDS])
        writer.writeheader()
        framework_labels = {item["key"]: item["label"] for item in self._frameworks}
        for control in self._controls:
            values = {**control, "framework_label": framework_labels.get(control.get("framework"), control.get("framework"))}
            writer.writerow({label: values.get(field) or "" for field, label in CSV_FIELDS})
        return stream.getvalue().encode("utf-8-sig")
