"""Shared normalization and JSON-type classification for planner responses."""
from __future__ import annotations

import json
from typing import Any


def normalize_model_response_text(text: str) -> str:
    """Strip surrounding whitespace and one optional Markdown code fence."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped

    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def model_response_json_type(raw_response: str) -> str:
    """Classify the same normalized JSON value consumed by the planner parser."""
    try:
        value: Any = json.loads(normalize_model_response_text(raw_response))
    except (json.JSONDecodeError, TypeError, ValueError):
        return "invalid_json"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if isinstance(value, str):
        return "string"
    if isinstance(value, (int, float)):
        return "number"
    return type(value).__name__
