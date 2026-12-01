"""Bounded labels that may be exposed for a masked JSON value."""

SENSITIVE_TYPES = (
    "unknown",
    "email",
    "phone",
    "postal_address",
    "government_id",
    "password",
    "api_token",
    "payment_card",
    "bank_account",
    "health",
    "biometric",
    "location",
    "internal",
)

JSON_VALUE_TYPES = ("STRING", "NUMBER", "BOOLEAN", "NULL")
SAFE_REDACTION_MARKERS = frozenset({
    "[REDACTED]",
    *(f"[REDACTED:{label}]" for label in JSON_VALUE_TYPES),
    *(f"[REDACTED:{item.upper()}]" for item in SENSITIVE_TYPES if item != "unknown"),
})


def is_redaction_marker(value: object) -> bool:
    """Accept only fixed, content-free labels in a previously masked value."""
    return isinstance(value, str) and value in SAFE_REDACTION_MARKERS
