"""Represent bounded text lines as decision units without splitting a line."""

from dataclasses import dataclass

from tempera.roe_rs.core.decision_unit import ParsedResponse


class TextUnitError(ValueError):
    """The observed text cannot be safely divided into complete lines."""


@dataclass(frozen=True, slots=True)
class PreparedText:
    parsed: ParsedResponse
    line_count: int


def prepare_text(
    text: str,
    *,
    source: str,
    max_text_chars: int,
    max_text_line_chars: int,
) -> PreparedText:
    if len(text) > max_text_chars or "\x00" in text or "\ufffd" in text:
        raise TextUnitError("text exceeds limits or is not decodable text")
    lines = text.splitlines(keepends=True)
    if any(len(line) > max_text_line_chars for line in lines):
        raise TextUnitError("text line exceeds limit")
    return PreparedText(
        parsed=ParsedResponse(
            source_body=text.encode("utf-8"),
            document={"source": source, "lines": lines},
            format="text",
        ),
        line_count=len(lines),
    )
