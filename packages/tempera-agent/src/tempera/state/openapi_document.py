"""Bounded, read-only OpenAPI document representation for model context."""
from __future__ import annotations

from typing import Any

import yaml

from tempera.state.openapi_discovery import (
    MAX_OPENAPI_DOCUMENT_BYTES,
    MAX_OPENAPI_DEPTH,
    MAX_OPENAPI_NODES,
    _has_bounded_structure,
    _is_openapi_document,
)

MAX_MARKDOWN_CHARS = 120_000
_METHODS = ("get", "head", "options", "post", "put", "patch", "delete", "trace")


def _text(value: Any, limit: int = 2_000) -> str:
    return " ".join(str(value).split())[:limit]


def _schema_lines(schema: Any, indent: int, depth: int) -> list[str]:
    if not isinstance(schema, dict) or depth > MAX_OPENAPI_DEPTH:
        return []
    prefix = " " * indent
    lines: list[str] = []
    if isinstance(schema.get("$ref"), str):
        lines.append(f"{prefix}- ref: `{_text(schema['$ref'], 300)}`")
    if isinstance(schema.get("type"), (str, list)):
        lines.append(f"{prefix}- type: `{_text(schema['type'], 100)}`")
    if isinstance(schema.get("format"), str):
        lines.append(f"{prefix}- format: `{_text(schema['format'], 100)}`")
    for key in ("default", "minimum", "maximum", "minLength", "maxLength", "pattern"):
        if key in schema and isinstance(schema[key], (str, int, float, bool)):
            lines.append(f"{prefix}- {key}: `{_text(schema[key], 300)}`")
    if isinstance(schema.get("enum"), list):
        values = ", ".join(f"`{_text(item, 100)}`" for item in schema["enum"][:32])
        lines.append(f"{prefix}- enum: {values}")
    required = schema.get("required")
    if isinstance(required, list) and required:
        values = ", ".join(f"`{_text(item, 100)}`" for item in required[:64])
        lines.append(f"{prefix}- required: {values}")
    properties = schema.get("properties")
    if isinstance(properties, dict):
        lines.append(f"{prefix}- properties:")
        for name, child in list(properties.items())[:64]:
            lines.append(f"{prefix}  - `{_text(name, 200)}`:")
            lines.extend(_schema_lines(child, indent + 6, depth + 1))
    if isinstance(schema.get("items"), dict):
        lines.append(f"{prefix}- items:")
        lines.extend(_schema_lines(schema["items"], indent + 2, depth + 1))
    for key in ("oneOf", "anyOf", "allOf"):
        variants = schema.get(key)
        if isinstance(variants, list):
            lines.append(f"{prefix}- {key}:")
            for variant in variants[:16]:
                lines.extend(_schema_lines(variant, indent + 2, depth + 1))
    return lines


def _parameter_lines(parameters: Any, indent: int = 2) -> list[str]:
    if not isinstance(parameters, list):
        return []
    lines: list[str] = []
    for parameter in parameters[:64]:
        if not isinstance(parameter, dict):
            continue
        name = _text(parameter.get("name", ""), 200)
        location = _text(parameter.get("in", ""), 50)
        if not name or not location:
            continue
        required = parameter.get("required") is True
        lines.append(" " * indent + f"- `{name}` in `{location}`; required: `{required}`")
        description = parameter.get("description")
        if description:
            lines.append(" " * (indent + 2) + f"description: {_text(description)}")
        lines.extend(_schema_lines(parameter.get("schema"), indent + 2, 0))
    return lines


def render_openapi_markdown(body: bytes | str) -> str | None:
    """Render an already-fetched OpenAPI document without resolving or fetching refs."""
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
    try:
        if len(text.encode("utf-8")) > MAX_OPENAPI_DOCUMENT_BYTES:
            return None
    except UnicodeEncodeError:
        return None
    try:
        document = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, TypeError, RecursionError):
        return None
    if not _has_bounded_structure(document) or not _is_openapi_document(document):
        return None

    info = document.get("info") if isinstance(document.get("info"), dict) else {}
    title = _text(info.get("title", "OpenAPI document"), 300)
    version = _text(info.get("version", ""), 100)
    lines = [f"# {title}"]
    if version:
        lines.append(f"Version: `{version}`")
    if info.get("description"):
        lines.append(_text(info["description"]))

    servers = document.get("servers")
    if isinstance(servers, list):
        lines.append("## Servers")
        for server in servers[:32]:
            if isinstance(server, dict) and server.get("url"):
                lines.append(f"- `{_text(server['url'], 2_000)}`")

    paths = document.get("paths", {})
    if isinstance(paths, dict):
        lines.append("## Operations")
        for path, path_item in list(paths.items())[:128]:
            if not isinstance(path, str) or not isinstance(path_item, dict):
                continue
            for method in _METHODS:
                operation = path_item.get(method)
                if not isinstance(operation, dict):
                    continue
                lines.append(f"### {method.upper()} {path}")
                for key in ("operationId", "summary", "description"):
                    if operation.get(key):
                        lines.append(f"{key}: {_text(operation[key])}")
                path_parameters = path_item.get("parameters")
                operation_parameters = operation.get("parameters")
                lines.extend(_parameter_lines(
                    (path_parameters if isinstance(path_parameters, list) else [])
                    + (operation_parameters if isinstance(operation_parameters, list) else [])
                ))
                request_body = operation.get("requestBody")
                if isinstance(request_body, dict):
                    lines.append(f"- request body required: `{request_body.get('required') is True}`")
                    content = request_body.get("content")
                    if isinstance(content, dict):
                        for media_type, media in list(content.items())[:32]:
                            lines.append(f"- request content: `{_text(media_type, 150)}`")
                            if isinstance(media, dict):
                                lines.extend(_schema_lines(media.get("schema"), 2, 0))
                security = operation.get("security")
                if isinstance(security, list):
                    lines.append(f"- security: `{_text(security, 1_000)}`")
                responses = operation.get("responses")
                if isinstance(responses, dict):
                    lines.append("- responses:")
                    for status, response in list(responses.items())[:32]:
                        lines.append(f"  - `{_text(status, 30)}`")
                        if isinstance(response, dict):
                            if response.get("description"):
                                lines.append(f"    description: {_text(response['description'])}")
                            content = response.get("content")
                            if isinstance(content, dict):
                                for media_type, media in list(content.items())[:32]:
                                    lines.append(f"    content: `{_text(media_type, 150)}`")
                                    if isinstance(media, dict):
                                        lines.extend(_schema_lines(media.get("schema"), 4, 0))

    components = document.get("components")
    if isinstance(components, dict):
        security_schemes = components.get("securitySchemes")
        if isinstance(security_schemes, dict):
            lines.append("## Security schemes")
            for name, scheme in list(security_schemes.items())[:32]:
                lines.append(f"- `{_text(name, 200)}`: {_text(scheme)}")

    return "\n".join(lines)[:MAX_MARKDOWN_CHARS]
