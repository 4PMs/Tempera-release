"""Run identity the Agent records in run.json so a finished Run can be linked to its environment."""
from __future__ import annotations

import re
from typing import Any

_MAX_LENGTH = 128
_RUN_ID = re.compile(r"[0-9a-f]{32}")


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


def requested_run_id(config: dict[str, Any]) -> str | None:
    """The run id the operator chose (so the Gateway session can start with the same one), or None to let the Agent pick.

    Exactly 32 lowercase hex characters, the form the Agent has always used for its run directory names.
    """
    value = config.get("run_id") if isinstance(config, dict) else None
    if value is None:
        return None
    if not isinstance(value, str) or not _RUN_ID.fullmatch(value):
        raise ValueError("run_id must be 32 lowercase hex characters")
    return value
