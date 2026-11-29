"""Reconstruct safe text from the JSON-backed line decisions."""

import json


class TextMaskError(ValueError):
    """The masked document does not cover the observed text lines."""


def reconstruct_text(masked_body: bytes, *, line_count: int) -> str:
    masked = json.loads(masked_body)
    if masked == "[REDACTED]":
        return masked
    if not isinstance(masked, dict):
        raise TextMaskError("masked text has invalid structure")
    filtered_lines = masked.get("lines")
    if filtered_lines == "[REDACTED]":
        return filtered_lines
    if (
        not isinstance(filtered_lines, list)
        or len(filtered_lines) != line_count
        or any(not isinstance(line, str) for line in filtered_lines)
    ):
        raise TextMaskError("masked text does not cover every line")
    return "".join(filtered_lines)
