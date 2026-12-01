"""Run identity the Agent records in run.json so a finished Run can be linked to its environment."""
from __future__ import annotations

from typing import Any

_MAX_LENGTH = 128


def environment_id(config: dict[str, Any]) -> str | None:
    """The environment id from the config, or None when it is absent or not a plain non-empty string."""
    value = config.get("environment_id") if isinstance(config, dict) else None
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > _MAX_LENGTH or any(ord(char) < 32 for char in value):
        return None
    return value


def run_identity(config: dict[str, Any]) -> dict[str, str]:
    """Fields to merge into run.json. Empty when the config names no environment."""
    value = environment_id(config)
    return {} if value is None else {"environment_id": value}
