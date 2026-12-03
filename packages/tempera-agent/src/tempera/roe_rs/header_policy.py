"""ROE-RS policy for HTTP response headers.

The response body goes through `RoeRsResponseFilter`; headers never did, so the transport dropped all of them except
Content-Type. A non-destructive security configuration review needs the non-sensitive ones (which security headers are
set, what the server discloses about itself, where a redirect points), so they are released here under a deny-by-default
policy. This runs inside ActionBoundary, after the body filter and before anything is stored or shown to a model.

Policy (``POLICY_ID``):

  retained    the header names in ``_RETAINED``: their value is kept after local rule masking (``mask_text``), with
              control characters removed and the length capped at ``_VALUE_LIMIT``.
  url         ``Location``/``Content-Location``/``Refresh``/``Link``: the URL is kept with every query value and any
              fragment and userinfo replaced by ``[REDACTED]``, then rule-masked.
  cookie      ``Set-Cookie``: the cookie name and its attributes (Secure, HttpOnly, SameSite, Path, Domain, Max-Age,
              Partitioned; Expires as a flag only) are kept; the value is always ``[REDACTED]``.
  auth        ``WWW-Authenticate``/``Proxy-Authenticate``: the scheme only.
  redacted    credential- and session-bearing names (``_REDACTED`` and any name containing token/secret/session/auth/key/
              csrf/password): name kept, value ``[REDACTED]``.
  volatile    clock-derived headers (Date, Age, Expires, Retry-After, request ids): name kept, value ``[not retained]``,
              so the stored metadata is the same for the same response.
  hop_by_hop  Connection/Keep-Alive/Transfer-Encoding/TE/Trailer: they describe the connection to the Gateway, not the
              target; name kept, value ``[not retained]``.
  withheld    every other header: name kept so its presence is known, value ``[not retained]``.

The header values are never sent to the ROE-RS screener model: only allow-listed structural values are kept, and they
are rule-masked like a body is in fast mode. Any failure here fails the whole response closed, as a body filter failure
does.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from tempera.roe_rs.local_mask import mask_text

POLICY_ID = "tempera.roe-rs.response-headers/1"
REDACTED = "[REDACTED]"
WITHHELD = "[not retained]"
_VALUE_LIMIT = 512
_HEADER_LIMIT = 64

_RETAINED = frozenset({
    # security response headers
    "content-security-policy", "content-security-policy-report-only", "strict-transport-security",
    "x-frame-options", "x-content-type-options", "x-xss-protection", "referrer-policy", "permissions-policy",
    "feature-policy", "cross-origin-opener-policy", "cross-origin-embedder-policy", "cross-origin-resource-policy",
    "x-permitted-cross-domain-policies", "x-dns-prefetch-control", "x-download-options", "x-robots-tag",
    "expect-ct", "origin-agent-cluster", "clear-site-data",
    # CORS
    "access-control-allow-origin", "access-control-allow-credentials", "access-control-allow-methods",
    "access-control-allow-headers", "access-control-expose-headers", "access-control-max-age",
    "timing-allow-origin",
    # server / framework disclosure
    "server", "x-powered-by", "x-aspnet-version", "x-aspnetmvc-version", "x-generator", "via", "x-runtime",
    # representation and caching
    "content-type", "content-length", "content-encoding", "content-language", "content-disposition",
    "cache-control", "pragma", "vary", "etag", "last-modified",
    "accept-ranges", "allow", "alt-svc", "upgrade",
    "report-to", "reporting-endpoints", "nel",
})
_URL_VALUED = frozenset({"location", "content-location", "refresh", "link"})
_AUTH_CHALLENGE = frozenset({"www-authenticate", "proxy-authenticate"})
_REDACTED = frozenset({"authorization", "proxy-authorization", "cookie", "x-api-key", "x-auth-token",
                       "x-csrf-token", "x-xsrf-token", "x-amz-security-token", "x-goog-iap-jwt-assertion"})
_SENSITIVE_WORD = re.compile(r"token|secret|session|auth|key|csrf|xsrf|passw|credential|signature|jwt", re.I)
_COOKIE_ATTRIBUTES = {"secure", "httponly", "samesite", "path", "domain", "max-age", "expires", "partitioned",
                      "priority"}
# Values that change with every response (clock-derived). Presence is kept, the value is not: a stored metadata object
# must be the same for the same response, or every request would look like new evidence to the progress detector.
_VOLATILE = frozenset({"date", "age", "expires", "retry-after", "x-request-id", "x-correlation-id"})
# Hop-by-hop headers describe the connection the response arrived on (Agent <-> Gateway), not the target's configuration.
_HOP_BY_HOP = frozenset({"connection", "keep-alive", "transfer-encoding", "te", "trailer", "proxy-connection"})
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_URL_IN_VALUE = re.compile(r"(?:https?://|/)[^\s<>\"';,]*")


class HeaderPolicyError(ValueError):
    pass


def _clean(value: str) -> str:
    value = _CONTROL.sub(" ", value).strip()
    value = mask_text(value)
    if len(value) > _VALUE_LIMIT:
        value = value[:_VALUE_LIMIT] + "…[truncated]"
    return value


def _redact_url(url: str) -> str:
    parts = urlsplit(url)
    netloc = parts.netloc
    if "@" in netloc:
        netloc = REDACTED + "@" + netloc.rsplit("@", 1)[1]
    query = urlencode([(key, REDACTED) for key, _ in parse_qsl(parts.query, keep_blank_values=True)], safe="[]")
    return urlunsplit((parts.scheme, netloc, parts.path, query, REDACTED if parts.fragment else ""))


def _cookie(value: str) -> str:
    pieces = [piece.strip() for piece in value.split(";")]
    name = pieces[0].split("=", 1)[0].strip() if pieces and "=" in pieces[0] else "?"
    kept = [f"{name}={REDACTED}"]
    for piece in pieces[1:]:
        key, _, attribute = piece.partition("=")
        key = key.strip().lower()
        if key in _COOKIE_ATTRIBUTES:
            kept.append(key if not attribute or key == "expires" else f"{key}={attribute.strip()}")
    return "; ".join(kept)


def _value(name: str, value: str) -> tuple[str, str]:
    """(treatment, released value) for one header."""
    if name == "set-cookie":
        return "cookie", _clean(_cookie(value))
    if name in _REDACTED:
        return "redacted", REDACTED
    if name in _AUTH_CHALLENGE:
        return "auth", _clean(value.strip().split(" ", 1)[0])
    if name in _URL_VALUED:
        return "url", _clean(_URL_IN_VALUE.sub(lambda m: _redact_url(m.group(0)), value))
    if name in _VOLATILE:
        return "volatile", WITHHELD
    if name in _HOP_BY_HOP:
        return "hop_by_hop", WITHHELD
    if name in _RETAINED:
        return "retained", _clean(value)
    if _SENSITIVE_WORD.search(name):
        return "redacted", REDACTED
    return "withheld", WITHHELD


def filter_response_headers(headers) -> dict:
    """The releasable view of one response's headers, or raise `HeaderPolicyError` (the caller fails closed).

    ``headers`` is an iterable of (name, value) pairs as the transport received them (duplicates kept), or None when the
    transport did not capture headers; that is recorded as ``captured: False``, never as "no headers".
    """
    if headers is None:
        return {"policy": POLICY_ID, "captured": False, "headers": []}
    released = []
    try:
        for name, value in headers:
            if not isinstance(name, str) or not isinstance(value, str):
                raise HeaderPolicyError("header name and value must be text")
            key = name.strip().lower()
            if not key or _CONTROL.search(key) or len(key) > 128:
                raise HeaderPolicyError("malformed header name")
            treatment, kept = _value(key, value)
            released.append({"name": key, "value": kept, "treatment": treatment})
    except HeaderPolicyError:
        raise
    except Exception as exc:  # noqa: BLE001 - any parsing problem withholds the response.
        raise HeaderPolicyError(type(exc).__name__) from None
    omitted = max(0, len(released) - _HEADER_LIMIT)
    return {"policy": POLICY_ID, "captured": True, "headers": released[:_HEADER_LIMIT], "omitted": omitted}


def model_view(meta) -> dict:
    """The compact form a model is shown: request method, status, what the body is, and the released headers.

    A withheld or redacted value is shown as such, so a model can tell "the header is present but its value is not
    released" from "the header is absent". ``headers_captured: False`` means the headers are unknown, not absent."""
    if not isinstance(meta, dict):
        return {"headers_captured": False}
    headers: dict[str, str] = {}
    for entry in meta.get("headers") or ():
        name, value = entry.get("name"), entry.get("value")
        if isinstance(name, str) and isinstance(value, str):
            headers[name] = f"{headers[name]} | {value}" if name in headers else value
    view = {"method": meta.get("method"), "status_code": meta.get("status_code"), "body": meta.get("body_state"),
            "headers_captured": bool(meta.get("captured"))}
    if view["headers_captured"]:
        view["headers"] = headers
        if meta.get("omitted"):
            view["headers_omitted"] = meta["omitted"]
    return view
