"""Logging for failures the console deliberately survives, so that surviving them is not silent.

Many reads here degrade on purpose (a Coordinator that does not answer, a cache that cannot be written, a Run directory that cannot be parsed):
the page still renders. Those paths are polled, so each failure is logged at most once per interval and key instead of on every call.
"""
from __future__ import annotations

import logging
import threading
import time

_last: dict[object, float] = {}
_lock = threading.Lock()


def warn_every(logger: logging.Logger, key: object, seconds: float, message: str, *args: object) -> bool:
    """Log a warning unless the same key was logged within `seconds`. Returns whether it was logged."""
    now = time.monotonic()
    with _lock:
        if now - _last.get(key, float("-inf")) < seconds:
            return False
        _last[key] = now
    logger.warning(message, *args)
    return True
