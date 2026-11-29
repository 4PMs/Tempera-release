"""Apply ROE-RS decisions to a JSON document."""

from tempera.roe_rs.core.decision_unit import ParsedResponse
from tempera.roe_rs.core.judge import interpret
from tempera.roe_rs.core.model_client import ModelClient
from tempera.roe_rs.json.json_mask import mask_response
from tempera.roe_rs.json.json_parse import parse_response
from tempera.roe_rs.json.json_units import unitize


def filter_parsed_json(
    parsed: ParsedResponse, roe_text: str, model_client: ModelClient
) -> bytes:
    """Judge every JSON node, validate coverage, and rebuild its safe document."""
    units = unitize(parsed)
    model_text = model_client.generate(roe_text, units)
    judgments = interpret(
        model_text,
        roe_text,
        units,
        require_grounding=not model_client.decision_model,
    )
    return mask_response(parsed, units, judgments)


def filter_json_body(
    body: bytes, content_type: str, roe_text: str, model_client: ModelClient
) -> bytes:
    return filter_parsed_json(parse_response(body, content_type), roe_text, model_client)
