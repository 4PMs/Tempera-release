from __future__ import annotations

import base64
import io
import re
import zipfile
from pathlib import Path
from typing import Any

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_CHARS = 120_000
MAX_ARCHIVE_BYTES = 60 * 1024 * 1024

def decode_document(encoded: str) -> bytes:
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid document encoding") from exc
    if not content:
        raise ValueError("the document is empty")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise ValueError("ROE document must be 20 MB or smaller")
    return content


def _text_bytes(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            pass
    return content.decode("utf-8", errors="replace")


def _guard_office_archive(content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) > 5000 or sum(item.file_size for item in members) > MAX_ARCHIVE_BYTES:
                raise ValueError("the Office document expands beyond the safe processing limit")
    except zipfile.BadZipFile as exc:
        raise ValueError("the Office document is damaged or invalid") from exc


def extract_document_text(filename: str, mime_type: str, content: bytes) -> tuple[str, str]:
    suffix = Path(filename).suffix.lower()
    if suffix in {".txt", ".md", ".csv", ".json", ".yaml", ".yml"} or mime_type.startswith("text/"):
        text, parser = _text_bytes(content), "text"
    elif suffix == ".pdf" or mime_type == "application/pdf":
        reader = PdfReader(io.BytesIO(content))
        if len(reader.pages) > 300:
            raise ValueError("PDF documents are limited to 300 pages")
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        parser = "pypdf"
    elif suffix == ".docx" or "wordprocessingml" in mime_type:
        _guard_office_archive(content)
        document = Document(io.BytesIO(content))
        parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            parts.extend(" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows)
        text, parser = "\n".join(parts), "python-docx"
    elif suffix == ".xlsx" or "spreadsheetml" in mime_type:
        _guard_office_archive(content)
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
        parts: list[str] = []
        cell_count = 0
        for sheet in workbook.worksheets:
            parts.append(f"## {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                cell_count += len(row)
                if cell_count > 200_000:
                    raise ValueError("Excel documents are limited to 200,000 cells")
                values = [str(value).strip() for value in row if value is not None and str(value).strip()]
                if values:
                    parts.append(" | ".join(values))
        text, parser = "\n".join(parts), "openpyxl"
    elif suffix == ".doc":
        raise ValueError("legacy .doc files are not supported; save the document as .docx or PDF")
    else:
        raise ValueError("unsupported document type")
    text = text.replace("\x00", "").strip()
    if not text:
        raise ValueError("no readable text was found in the document")
    return text[:MAX_EXTRACTED_CHARS], parser


def _line_value(text: str, labels: tuple[str, ...]) -> tuple[str, str] | None:
    pattern = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?im)^\s*[-*]?\s*(?:{pattern})\s*[:：]\s*(.+?)\s*$", text)
    return (match.group(1).strip(), match.group(0).strip()) if match else None


def heuristic_interpretation(text: str, filename: str) -> dict[str, Any]:
    form: dict[str, Any] = {}
    evidence: list[dict[str, Any]] = []
    mappings = (("company_name", ("회사", "기업")), ("engagement_name", ("프로젝트", "과업")), ("emergency_contact", ("긴급 연락", "비상 연락")))
    for key, labels in mappings:
        found = _line_value(text, labels)
        if found:
            form[key] = found[0]
            evidence.append({"field": key, "source_excerpt": found[1], "confidence": 0.98})
    heading = re.search(r"(?m)^#\s+(.+)$", text)
    if heading:
        form["label"] = re.sub(r"\s*예시\s*$", "", heading.group(1)).strip()
        evidence.append({"field": "label", "source_excerpt": heading.group(0), "confidence": 0.95})
    validity = _line_value(text, ("유효 기간", "테스트 기간", "기간"))
    if validity:
        dates = re.findall(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?", validity[0])
        if len(dates) >= 2:
            form["valid_from"], form["valid_until"] = dates[0].replace(" ", "T"), dates[1].replace(" ", "T")
            evidence.extend({"field": field, "source_excerpt": validity[1], "confidence": 0.96} for field in ("valid_from", "valid_until"))
    retention = re.search(r"(?m)^.*?(\d+)\s*일\s*보존.*$", text)
    if retention:
        form["data_policy"] = {"retention_days": int(retention.group(1))}
        evidence.append({"field": "data_policy", "source_excerpt": retention.group(0).strip()[:300], "confidence": 0.95})
    stops = [line.lstrip("-* ").strip() for line in text.splitlines() if any(term in line for term in ("즉시 중지", "중지 요청", "시 중지"))]
    if stops:
        form["stop_conditions"] = stops[:10]
    warnings = []
    if "valid_from" not in form:
        warnings.append("유효 기간을 확인하지 못했습니다.")
    return {"form": form, "evidence": evidence, "warnings": warnings, "source_filename": filename}
