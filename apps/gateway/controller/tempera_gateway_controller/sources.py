from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_KEYS = re.compile(
    r"(^|[_-])(authorization|cookie|set-cookie|token|access_token|refresh_token|api_key|password|passwd|secret)($|[_-])",
    re.IGNORECASE,
)


def _redact_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return value
    if not parsed.query:
        return value
    pairs = [
        (key, "[REDACTED]" if SENSITIVE_KEYS.search(key) else item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(pairs), parsed.fragment))


def redact_secrets(value: Any, *, parent_key: str = "") -> Any:
    if SENSITIVE_KEYS.search(parent_key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(key): redact_secrets(item, parent_key=str(key)) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_secrets(item, parent_key=parent_key) for item in value]
    if isinstance(value, str) and (parent_key.lower() in {"path", "uri", "url", "request_uri"} or "?" in value):
        return _redact_url(value)
    return value


def capture_cursor(path: Path) -> dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    if not path.is_file():
        return {"path": str(path), "inode": None, "offset": 0, "captured_at": timestamp, "missing": True}
    stat = path.stat()
    return {
        "path": str(path), "inode": int(getattr(stat, "st_ino", 0)), "offset": stat.st_size,
        "captured_at": timestamp, "missing": False,
    }


class JsonLogSource:
    def __init__(self, name: str, path: Path):
        self.name = name
        self.path = Path(path)

    def health(self) -> dict[str, Any]:
        configured = bool(str(self.path))
        exists = self.path.is_file()
        readable = exists and os.access(self.path, os.R_OK)
        return {
            "configured": configured, "exists": exists, "readable": readable,
            "ready": configured and readable,
            "detail": str(self.path) if readable else f"unreadable or missing: {self.path}",
        }

    def cursor(self) -> dict[str, Any]:
        return capture_cursor(self.path)

    def extract(self, cursor: dict[str, Any], destination: Path, *, gateway_port: int | None = None) -> dict[str, Any]:
        warnings: list[str] = []
        partial = False
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.is_file():
            destination.write_text("", encoding="utf-8")
            return {
                "path": str(destination), "records": 0, "bytes": 0, "warnings": [f"{self.name}: source missing"],
                "partial": True,
            }
        stat = self.path.stat()
        inode = int(getattr(stat, "st_ino", 0))
        offset = int(cursor.get("offset") or 0)
        if cursor.get("missing"):
            warnings.append(f"{self.name}: source was missing at session start")
            partial = True
            offset = 0
        elif cursor.get("inode") != inode:
            warnings.append(f"{self.name}: log rotation detected; only current file was extracted")
            partial = True
            offset = 0
        elif stat.st_size < offset:
            warnings.append(f"{self.name}: log truncation detected; extraction restarted at byte zero")
            partial = True
            offset = 0
        records = 0
        with self.path.open("rb") as source, destination.open("w", encoding="utf-8") as target:
            source.seek(offset)
            for raw in source:
                try:
                    value = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    warnings.append(f"{self.name}: malformed JSON line omitted")
                    partial = True
                    continue
                if gateway_port is not None:
                    match = _matches_gateway_port(value, gateway_port)
                    if match is None:
                        warning = f"{self.name}: records without listener metadata omitted"
                        if warning not in warnings:
                            warnings.append(warning)
                        partial = True
                    if not match:
                        continue
                target.write(json.dumps(redact_secrets(value), ensure_ascii=False, sort_keys=True) + "\n")
                records += 1
        return {
            "path": str(destination), "records": records, "bytes": destination.stat().st_size,
            "warnings": warnings, "partial": partial,
        }


def _matches_gateway_port(value: Any, port: int) -> bool | None:
    """Match trusted listener metadata; unassignable shared records stay out of run evidence."""
    if not isinstance(value, dict):
        return None
    if "src_port" in value or "dest_port" in value:
        return value.get("src_port") == port or value.get("dest_port") == port
    logger = str(value.get("logger") or "")
    if logger.startswith("http.log.access.tempera-"):
        return logger == f"http.log.access.tempera-{port}"
    transaction = value.get("transaction") or {}
    if "host_port" in transaction:
        return str(transaction["host_port"]) == str(port)
    return None

