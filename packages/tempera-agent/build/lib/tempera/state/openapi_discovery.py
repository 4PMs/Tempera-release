"""Bounded, value-free OpenAPI endpoint discovery.

Only explicitly identified OpenAPI document URLs are parsed. The parser performs no
network access, ignores document ``servers`` and ``$ref`` targets, and returns only
method/URL/parameter-shape summaries for the normal discovery pipeline.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urljoin, urlparse, urlunparse

import yaml

from tempera.state.surface import EndpointMetadata, EndpointParameter

MAX_OPENAPI_DOCUMENT_BYTES = 512 * 1024
MAX_OPENAPI_DEPTH = 32
MAX_OPENAPI_NODES = 10_000
MAX_OPENAPI_PATHS = 128
MAX_OPENAPI_OPERATIONS = 256
MAX_OPENAPI_PARAMETERS = 64
MAX_OPENAPI_PATH_LENGTH = 2_048
MAX_OPENAPI_PARAMETER_NAME_LENGTH = 256
MAX_OPENAPI_TYPE_LENGTH = 64
MAX_OPENAPI_SERVER_URL_LENGTH = 2_048

_OPERATION_METHODS = ("get", "head", "options", "post")
_EXPLICIT_OPENAPI_FILENAMES = frozenset(
    {
        "openapi.json",
        "openapi.yaml",
        "openapi.yml",
        "swagger.json",
        "swagger.yaml",
        "swagger.yml",
    }
)
_EXPLICIT_OPENAPI_PATH_SUFFIXES = (
    "/api-docs",
    "/v2/api-docs",
    "/v3/api-docs",
)
_FORM_CONTENT_TYPES = (
    "application/x-www-form-urlencoded",
    "multipart/form-data",
)
_OPENAPI_CONTENT_TYPES = frozenset(
    {
        "application/json",
        "application/octet-stream",
        "application/x-yaml",
        "application/yaml",
        "text/plain",
        "text/x-yaml",
        "text/yaml",
    }
)


@dataclass(frozen=True)
class OpenAPIDiscoveredEndpoint:
    """An operation discovered from one already-fetched OpenAPI document."""

    url: str
    endpoint: EndpointMetadata


def is_explicit_openapi_document_url(url: str) -> bool:
    """Return whether ``url`` explicitly identifies an OpenAPI document."""
    try:
        parsed = urlparse(url)
        _ = parsed.port
    except ValueError:
        return False
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
    ):
        return False
    path = parsed.path.rstrip("/").lower()
    filename = path.rsplit("/", 1)[-1]
    return filename in _EXPLICIT_OPENAPI_FILENAMES or path.endswith(
        _EXPLICIT_OPENAPI_PATH_SUFFIXES
    )


def _has_bounded_structure(value: Any) -> bool:
    node_count = 0
    active: set[int] = set()

    def visit(node: Any, depth: int) -> bool:
        nonlocal node_count
        node_count += 1
        if node_count > MAX_OPENAPI_NODES or depth > MAX_OPENAPI_DEPTH:
            return False
        if not isinstance(node, (dict, list)):
            return True
        node_id = id(node)
        if node_id in active:
            return False
        active.add(node_id)
        try:
            if isinstance(node, dict):
                children: Iterable[Any] = (
                    child for item in node.items() for child in item
                )
            else:
                children = iter(node)
            return all(visit(child, depth + 1) for child in children)
        finally:
            active.remove(node_id)

    return visit(value, 0)


def _is_openapi_document(document: Any) -> bool:
    if not isinstance(document, dict) or not isinstance(document.get("paths"), dict):
        return False
    openapi_version = document.get("openapi")
    swagger_version = document.get("swagger")
    return isinstance(openapi_version, str) or swagger_version == "2.0"


def _safe_operation_path(path: Any) -> str | None:
    if not isinstance(path, str) or not path.startswith("/"):
        return None
    if not path or len(path) > MAX_OPENAPI_PATH_LENGTH:
        return None
    if any(ord(character) < 32 for character in path) or "\\" in path:
        return None
    parsed = urlparse(path)
    if parsed.scheme or parsed.netloc or parsed.query or parsed.fragment:
        return None
    decoded_path = parsed.path
    for _ in range(MAX_OPENAPI_PATH_LENGTH):
        next_path = unquote(decoded_path)
        if next_path == decoded_path:
            break
        decoded_path = next_path
    else:
        return None
    if (
        any(ord(character) < 32 for character in decoded_path)
        or "\\" in decoded_path
        or ";" in decoded_path
    ):
        return None
    if any(segment in {".", ".."} for segment in decoded_path.split("/")):
        return None
    return path


def _document_origin(document_url: str) -> str | None:
    try:
        parsed = urlparse(document_url)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or parsed.hostname is None:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if port is not None and not 0 < port <= 65535:
        return None
    return urlunparse((parsed.scheme, parsed.netloc, "", "", "", ""))


def _resolved_port(parsed: Any) -> int | None:
    try:
        if parsed.port is not None:
            return parsed.port
    except ValueError:
        return None
    return {"http": 80, "https": 443}.get(parsed.scheme)


def _same_origin(url_a: str, url_b: str) -> bool:
    try:
        parsed_a = urlparse(url_a)
        parsed_b = urlparse(url_b)
    except ValueError:
        return False
    return (
        parsed_a.scheme.lower() == parsed_b.scheme.lower()
        and parsed_a.hostname == parsed_b.hostname
        and _resolved_port(parsed_a) == _resolved_port(parsed_b)
    )


def _safe_server_url(document_url: str, raw_url: Any) -> str | None:
    if (
        not isinstance(raw_url, str)
        or not raw_url
        or len(raw_url) > MAX_OPENAPI_SERVER_URL_LENGTH
        or "{" in raw_url
        or "}" in raw_url
    ):
        return None
    try:
        absolute = urljoin(document_url, raw_url)
        parsed = urlparse(absolute)
        _ = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not _same_origin(document_url, absolute)
    ):
        return None
    safe_path = _safe_operation_path(parsed.path or "/")
    if safe_path is None:
        return None
    return urlunparse(
        (parsed.scheme, parsed.netloc, safe_path.rstrip("/"), "", "", "")
    )


def _operation_base_url(
    document_url: str, document: dict[str, Any], origin: str
) -> str:
    servers = document.get("servers")
    if isinstance(servers, list):
        for server in servers:
            if not isinstance(server, dict):
                continue
            safe_server = _safe_server_url(document_url, server.get("url"))
            if safe_server is not None:
                return safe_server

    if document.get("swagger") == "2.0":
        host = document.get("host")
        schemes = document.get("schemes")
        origin_scheme = urlparse(origin).scheme
        if isinstance(schemes, list) and origin_scheme not in schemes:
            return origin
        raw_base_path = document.get("basePath", "/")
        if not isinstance(raw_base_path, str) or not raw_base_path.startswith("/"):
            return origin
        candidate = (
            f"{origin_scheme}://{host}{raw_base_path}"
            if isinstance(host, str) and host
            else f"{origin}{raw_base_path}"
        )
        safe_server = _safe_server_url(document_url, candidate)
        if safe_server is not None:
            return safe_server
    return origin


def _parameter_location(raw_location: Any) -> str | None:
    if raw_location in {"query", "path", "header"}:
        return str(raw_location)
    if raw_location == "formData":
        return "form"
    if raw_location == "body":
        return "body"
    return None


def _schema_type(schema: Any) -> str | None:
    if not isinstance(schema, dict):
        return None
    value = schema.get("type")
    return (
        value
        if isinstance(value, str) and 0 < len(value) <= MAX_OPENAPI_TYPE_LENGTH
        else None
    )


def _parameters_from_list(raw_parameters: Any) -> list[EndpointParameter]:
    if not isinstance(raw_parameters, list):
        return []
    parameters: list[EndpointParameter] = []
    for raw_parameter in raw_parameters:
        if len(parameters) >= MAX_OPENAPI_PARAMETERS:
            break
        if not isinstance(raw_parameter, dict) or "$ref" in raw_parameter:
            continue
        name = raw_parameter.get("name")
        location = _parameter_location(raw_parameter.get("in"))
        if (
            not isinstance(name, str)
            or not name
            or len(name) > MAX_OPENAPI_PARAMETER_NAME_LENGTH
            or location is None
        ):
            continue
        schema = raw_parameter.get("schema")
        input_type = _schema_type(schema) or (
            raw_parameter.get("type")
            if isinstance(raw_parameter.get("type"), str)
            and len(raw_parameter["type"]) <= MAX_OPENAPI_TYPE_LENGTH
            else None
        )
        parameters.append(
            EndpointParameter(
                name=name,
                location=location,
                input_type=input_type,
                required=(
                    raw_parameter.get("required") is True
                    if "required" in raw_parameter
                    else None
                ),
            )
        )
    return parameters


def _request_body_parameters(
    operation: dict[str, Any],
) -> tuple[str | None, list[EndpointParameter]]:
    request_body = operation.get("requestBody")
    if not isinstance(request_body, dict) or "$ref" in request_body:
        return None, []
    content = request_body.get("content")
    if not isinstance(content, dict):
        return None, []

    content_type: str | None = None
    location = "body"
    media: Any = None
    if isinstance(content.get("application/json"), dict):
        content_type = "application/json"
        media = content[content_type]
    else:
        for form_content_type in _FORM_CONTENT_TYPES:
            if isinstance(content.get(form_content_type), dict):
                content_type = form_content_type
                location = "form"
                media = content[form_content_type]
                break
    if content_type is None or not isinstance(media, dict):
        return None, []

    schema = media.get("schema")
    if not isinstance(schema, dict) or "$ref" in schema:
        return content_type, []
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return content_type, []
    required_names = {
        name
        for name in schema.get("required", [])
        if isinstance(name, str)
    } if isinstance(schema.get("required", []), list) else set()

    parameters: list[EndpointParameter] = []
    for name, property_schema in properties.items():
        if len(parameters) >= MAX_OPENAPI_PARAMETERS:
            break
        if (
            not isinstance(name, str)
            or not name
            or len(name) > MAX_OPENAPI_PARAMETER_NAME_LENGTH
        ):
            continue
        parameters.append(
            EndpointParameter(
                name=name,
                location=location,
                input_type=_schema_type(property_schema),
                required=name in required_names,
            )
        )
    return content_type, parameters


def _merge_parameters(
    path_parameters: list[EndpointParameter],
    operation_parameters: list[EndpointParameter],
    body_parameters: list[EndpointParameter],
) -> list[EndpointParameter]:
    merged: dict[tuple[str, str], EndpointParameter] = {}
    for parameter in path_parameters + operation_parameters + body_parameters:
        merged[(parameter.name, parameter.location)] = parameter
        if len(merged) >= MAX_OPENAPI_PARAMETERS:
            break
    return list(merged.values())


def _operation_content_type(
    document: dict[str, Any],
    operation: dict[str, Any],
    request_body_content_type: str | None,
    parameters: list[EndpointParameter],
) -> str | None:
    if request_body_content_type is not None:
        return request_body_content_type
    if not any(parameter.location in {"form", "body"} for parameter in parameters):
        return None
    consumes = operation.get("consumes", document.get("consumes"))
    if isinstance(consumes, list):
        for value in consumes:
            if isinstance(value, str) and value in {
                "application/json",
                *_FORM_CONTENT_TYPES,
            }:
                return value
    return None


def discover_openapi_endpoints(
    document_url: str,
    content_type: str | None,
    body: str,
) -> list[OpenAPIDiscoveredEndpoint]:
    """Parse one explicit OpenAPI document into bounded operation candidates.

    The function is pure, accepts only safe same-origin server prefixes, and never
    resolves external ``servers`` or ``$ref`` URLs.
    Invalid, oversized, deeply nested, or unsupported documents return an empty list.
    """
    if not is_explicit_openapi_document_url(document_url):
        return []
    normalized_content_type = (
        content_type.split(";", 1)[0].strip().lower()
        if isinstance(content_type, str)
        else None
    )
    if (
        normalized_content_type is not None
        and normalized_content_type not in _OPENAPI_CONTENT_TYPES
    ):
        return []
    if not isinstance(body, str):
        return []
    try:
        body_size = len(body.encode("utf-8"))
    except UnicodeEncodeError:
        return []
    if body_size > MAX_OPENAPI_DOCUMENT_BYTES:
        return []
    origin = _document_origin(document_url)
    if origin is None:
        return []
    try:
        document = yaml.safe_load(body)
    except (yaml.YAMLError, ValueError, TypeError, RecursionError):
        return []
    if not _has_bounded_structure(document) or not _is_openapi_document(document):
        return []

    paths = document["paths"]
    operation_base_url = _operation_base_url(document_url, document, origin)
    discovered: list[OpenAPIDiscoveredEndpoint] = []
    operation_count = 0
    for raw_path, path_item in list(paths.items())[:MAX_OPENAPI_PATHS]:
        safe_path = _safe_operation_path(raw_path)
        if safe_path is None or not isinstance(path_item, dict):
            continue
        path_parameters = _parameters_from_list(path_item.get("parameters"))
        for method in _OPERATION_METHODS:
            operation = path_item.get(method)
            if not isinstance(operation, dict):
                continue
            if operation_count >= MAX_OPENAPI_OPERATIONS:
                return discovered
            operation_count += 1
            operation_parameters = _parameters_from_list(operation.get("parameters"))
            request_content_type, request_parameters = _request_body_parameters(operation)
            parameters = _merge_parameters(
                path_parameters, operation_parameters, request_parameters
            )
            content_type_value = _operation_content_type(
                document, operation, request_content_type, parameters
            )
            discovered.append(
                OpenAPIDiscoveredEndpoint(
                    url=f"{operation_base_url.rstrip('/')}{safe_path}",
                    endpoint=EndpointMetadata(
                        method=method.upper(),
                        discovery_source="openapi_operation",
                        content_type=content_type_value,
                        parameters=parameters,
                    ),
                )
            )
    return discovered
