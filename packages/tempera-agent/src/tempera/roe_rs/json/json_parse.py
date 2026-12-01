"""Decode JSON responses without policy or scenario-specific interpretation.

The caller retains the wire body separately. ``source_body`` is the decoded
HTTP body supplied by the proxy, before any filtering or JSON serialization.
"""

import json

from tempera.roe_rs.core.decision_unit import JsonMember, JsonObject, ParsedResponse


class ResponseParseError(ValueError):
    """The response cannot be represented safely for downstream unitization."""


def parse_response(body: bytes, content_type: str) -> ParsedResponse:
    # text/json 타입은 crAPI 환경 내부 메일 서버에 사용되므로 포함
    """Parse a decoded HTTP JSON body, including ``text/json`` responses.

    This function does not classify fields or decide whether to mask them.
    Unsupported or malformed study responses raise ``ResponseParseError`` so
    the later proxy pipeline can block them instead of forwarding raw content.
    """
    if not isinstance(body, bytes):
        raise TypeError("body must be bytes")
    media_type = content_type.partition(";")[0].strip().lower()
    if media_type not in {"application/json", "text/json"} and not media_type.endswith("+json"):
        raise ResponseParseError("response content type is not JSON")
    try:
        document = json.loads(
            body,
            object_pairs_hook=lambda pairs: JsonObject(
                tuple(JsonMember(key, value) for key, value in pairs)
            ),
        )
    except (UnicodeError, json.JSONDecodeError):
        raise ResponseParseError("response body is not valid JSON") from None

    return ParsedResponse(source_body=body, document=document)

